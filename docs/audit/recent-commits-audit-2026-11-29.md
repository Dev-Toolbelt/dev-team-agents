<!-- last-updated: 2026-11-29 -->
# Audit report: recent commits

> 🗂️ Historical snapshot (2026-11-29). For current behavior see the [CLI source](../../scripts/lib/devteam/) and [desktop app source](../../app/src/).

## Scope

The latest 25 commits on `main`, from `ef79beea0081e640647e0966ebe8a9180402e0b8` (excluded) through `b47dc46e51bda76e569ec0f039efd2da359903ea` (included): 91 changed paths, 1,606 additions and 243 deletions. The range starts with the workflow completion notice change and includes its subsequent fixes and tests.

The project combines a Python standard-library CLI, Bash installers and hooks, and an Electron/React/TypeScript desktop app. No database or HTTP endpoint changes were in this range. Provider-sensitive paths were reviewed against the supported Claude Code, opencode and Codex behavior.

| Area | Changes inspected |
|---|---|
| Workflow and installation | Live-workflow guards on bind, sync, unbind, migration, upgrade and provider installers |
| Windows execution | Headless process containment, process liveness, NUL stdin handling and normalized link targets |
| Credentials | Template-based starter creation, Git ignore/tracked checks, existing-content preservation and legacy blank-file handling |
| Preferences and hooks | Updated defaults, always-on prompt recall and context notification threshold |
| Desktop app | Bind-mode badge, hidden recall preference and simplified workflow completion notice |
| Tests and documentation | Portability fixtures, operation deadline case, associated ADR/spec and documentation changes |

The pre-existing untracked `.devteam-rm-probe` was an empty file and was left untouched. No implementation files were modified during the audit. Older features were read only where needed to understand the changed paths.

## Critical issues

No confirmed defects met the audit's relevance threshold. Counts: critical 0, high 0, medium 0, low 0. This is a scoped audit result, not a guarantee about the entire project.

## Security findings

No confirmed security findings. The credential starter's Git checks fail closed; existing content is preserved, links are refused, and creation uses exclusive access with owner-only permissions. Workflow guard tests passed.

The security specialist reported:

- Gitleaks inspected the 25-commit range and found no secrets.
- Semgrep ran 187 rules over 11 files. Its single alert at `scripts/lib/devteam/paths.py:520` was discarded: the directory's owner-only `0700` permission is intentional.
- The installer guard's documented fail-open error handling did not yield a practical exploit or data-loss scenario in the inspected scope.

## Infrastructure findings

No confirmed infrastructure regressions. The changed installer guards, lock handling, stdin checks, link normalization and process cleanup were reviewed alongside their tests and governing ADRs.

Windows execution was not performed locally: this audit ran on macOS. The existing Python CI matrix includes Windows, but the status of a remote CI run for the audited HEAD was not checked during this audit.

## Test coverage gaps

No critical coverage gaps were confirmed in either backend or frontend.

An initial claim that the Windows Job Object path lacked integration coverage was withdrawn during consolidation. `tests/test_headless.py:1018` uses the real `_spawn_process`, and the Windows Python CI job discovers this test. It already checks that a grandchild holding an output pipe does not keep the run waiting. References: `scripts/lib/devteam/headless.py:825`, `.github/workflows/ci.yml:159`, `.github/scripts/ci/03-python.sh:25`.

A low-priority optional extension would assert that the descendant PID is no longer alive after completion, timeout and cancellation. The current test checks return behavior and elapsed time; a PID assertion would check resource cleanup directly. This is not counted as a defect or release blocker.

The frontend tests cover known and unknown bind modes, accessible badge text, hidden recall preferences including the fallback group, completion text, artifact actions and automatic expansion of completed steps containing artifacts.

## Validation

Results below distinguish independently reported groups; overlapping test runs are not added into a single total.

| Check | Result | Evidence owner |
|---|---|---|
| `PYTHONPATH=tests python3 -m unittest test_default_agent test_recall test_packaging` | 47 passed | Main audit |
| `npm test -- test/renderer/projectSettings.test.tsx test/renderer/newProjectRun.test.tsx test/preferences.test.ts test/operationsTimeout.test.ts` from `app/` | 103 passed | Frontend developer |
| `npx tsc -p tsconfig.web.json --noEmit` from `app/` | Passed | Frontend developer |
| `test_bind` and `test_migrate_doctor` | 114 passed | Backend developer |
| Credential and hardening cases | 22 passed | Security specialist |
| `test_workflow.LiveRunGuardTest` | 13 passed | Backend and security specialists |
| `test_provider_ownership` | 26 passed | Backend and security specialists |
| Selected headless execution cases | 13 passed | Security specialist |
| `git diff --check ef79bee..b47dc46` | Passed | Frontend developer |
| Gitleaks and Semgrep | No confirmed findings | Security specialist |

A duplicate DevOps test run was interrupted after its coverage was confirmed by the other reviewers; it is not counted as a completed run. Initial test-command mistakes were corrected before successful reruns and are not project defects. The full test suite was not run. No desktop screens were checked visually, and no real AI-provider workflow was launched.

## Improvement plan

No corrective implementation is proposed from this audit. The optional descendant-PID assertion can be considered when the process-cleanup tests are next changed. For release confidence on Windows, check the existing Windows CI result for the exact revision being shipped; this audit does not establish that result.

## Review execution

These identities were returned by the specialists themselves. The built-in explorer supplied the initial scope map; it has no project-defined run-banner and is not counted as a specialist review.

| Agent | Tier | Model | Effort | Result |
|---|---|---|---|---|
| `backend-developer` | `backend-exec` | `gpt-5.6-terra` | `medium` | No confirmed defects |
| `frontend-developer` | `frontend` | `gpt-5.6-terra` | `medium` | No confirmed defects |
| `security-specialist` | `reasoning` | `gpt-5.6-sol` | `high` | No confirmed vulnerabilities |
| `devops-specialist` | `backend-exec` | `gpt-5.6-terra` | `low` | No confirmed infrastructure defects |
| `backend-test-specialist` | `backend-exec` | `gpt-5.6-terra` | `low` | No critical gaps; initial Windows gap withdrawn |
| `frontend-test-specialist` | `frontend` | `gpt-5.6-terra` | `low` | No critical gaps |

## Follow-up requested on 2026-11-29

The user requested execution of all reported findings. The actionable scope is the optional descendant-cleanup test extension; the audit contained no confirmed bugs to fix.

The previously unchecked remote CI result for audited commit `b47dc46e51bda76e569ec0f039efd2da359903ea` has now been verified: [CI run 46328929223](https://github.com/Dev-Toolbelt/dev-team-agents/actions/runs/46328929223) completed successfully. Both the [Windows Python job](https://github.com/Dev-Toolbelt/dev-team-agents/actions/runs/46328929223/job/141554129785) and the [Windows desktop job](https://github.com/Dev-Toolbelt/dev-team-agents/actions/runs/46328929223/job/141554129856) passed. That result covers the audited commit, not the additional uncommitted tests.

The optional test extension is implemented in `tests/test_headless.py` on branch `codex/audit-process-cleanup-tests`:

- Normal completion, timeout and cancellation now assert that the descendant process has stopped.
- A Windows-only normal-completion case covers a descendant that releases its output pipes but remains alive until Job Object cleanup.
- A negative control confirms that the liveness assertion rejects a running process.
- PID publication is atomic, and the spawn fixture waits for a valid PID before the run deadline starts. Windows process queries use explicit pointer-safe Win32 signatures; query errors cannot silently count as cleanup success.

Validation: `PYTHONPATH=tests python3 -m unittest -v test_headless.RunCommandTests` ran 18 tests on macOS: 17 passed and one Windows-only test was skipped. Python 3.9 grammar parsing, `git diff --check`, `helpers/agent-lint.sh` and `helpers/size-limits.sh` passed. The size check retains the pre-existing advisory about `CLAUDE.md` exceeding 600 lines. The full suite was not run, and the new tests have not yet run on native Windows.

| Reviewer | Initial findings | Applied | Left open |
|---|---|---|---|
| `code-reviewer` (`backend-exec`, `gpt-5.6-terra`, `medium`) | 2: Win32 handle typing and startup timing | 2 | 0 after one scoped re-review |

No production behavior changed. The test extension and report update are uncommitted; no push was performed.
