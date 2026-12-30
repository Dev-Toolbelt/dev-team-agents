# Plan - Fix harness access, honest failures and resume for workflows on Windows

**Status:** Closed on 2026-12-29 without step 1; step 7 was built afterwards. The cause on the affected machine was established the same day (see the update below); the step that confirms the fix there is reopened.

> **Closing note (2026-12-29).**
> - **Step 1, not done:** the maintainer has no access to the affected machine. The diagnostics came back from a different machine, which has no devteam store, so they neither support nor rule out candidates A to E. On that machine Codex granted read access to `AppData` in 13 seconds and completed.
> - **Step 7, built later the same day without step 1:** `devteam store access` reports the Codex sandbox group's read access to `core`, and `--repair` restores it and verifies it with a sandbox read (ADR-0137, decision 6). The messages about an unreadable harness name it first. It was exercised on a throwaway store on the maintainer's machine, never on the affected one, so it repairs a missing grant and does not show that a missing grant is the cause there. It covers `core` only: a pre-run check and a tool run with no project work under the data store, and can still fail when the sandbox cannot read that folder's parents (ADR-0137, decision 6).
> - **Simulated here (2026-12-29):** with the Codex sandbox group removed from a throwaway store, 2.60.1 reproduced the report: it wrote `docs/product/client-briefing.md` and failed with the same message. The fixed code stopped before the session and explained why; `devteam bind --mode copy` plus Resume then wrote `docs/product/briefing.md` with the store still blocked. The pre-run check stops with the reason, but copy mode does not help it. A read grant on `core` alone made the read check pass, with no grant on `data`. This shows the effect of a missing grant, not why it was missing on the affected machine.
> - **Resume after an update, simulated:** a run that failed on 2.60.1 passes the baseline check when the fixed version does the first sync. If release 2.61.0 synced the project first, it stays refused and a new run is needed.
> - **To reopen:** run the commands under "Evidence needed from the user's machine" there. `codex` may be missing from PATH when only the Codex desktop app is installed; look in `%LOCALAPPDATA%\OpenAI\Codex\bin`.

> **Update (2026-12-29, after the closing note).**
> - **Cause established on the affected machine:** the `dev-team-agents` folders in `%LOCALAPPDATA%` and `%APPDATA%` have inheritance off, so the group's grant on `AppData` never reaches them. Most other program folders there are the same, so devteam did not cause it. Who turned it off is not known. This supersedes the 'not confirmed' wording above (ADR-0137, amendment of 2026-12-29).
> - **Reopened step:** confirm a project run and the tool-folder repair on the affected machine. Not done yet.
> - **Built:** `store access --repair` now covers the two working folders (`tool-clarify`, `tool-outputs`), and the app has a Repair access button.
> - **Evidence (2026-12-29, Codex 0.175.0, throwaway store with the affected machine's access lists):** the check stopped before the session with its reason; `--repair` took 9 s; afterwards a real no-project pre-run check returned its questions and a real no-project Design system run completed and wrote both files. Only the machine's folder (attributes) and the two working folders gained access. Not yet confirmed on the affected machine (ADR-0137, amendment of 2026-12-29).

> **Pre-flight decisions (2026-12-28).**
> 1. The whole plan is approved. Step 7 waits for the evidence of step 1.
> 2. Read access to the core is restored by an explicit repair command: read and execute only, on `core` only. Never applied automatically.
> 3. Resume after an update refreshes the baseline only when devteam's own sync moved the bind and nothing had drifted before it.
> 4. Whether Codex's own `AppData` grant makes the data store (including `secrets`) readable is a separate security task, not part of this plan.
> 5. Work happens in the worktree `fix/windows-harness-access`, based on `origin/main`. Local commits only: no push, no PR, no merge.
> 6. Step 8 may use a Codex model session and change ACLs on a throwaway store on the maintainer's machine, nowhere else.

Code analyzed: `origin/main` at `5da1d079` (release 2.61.0). Codex source read at tag `rust-v0.175.0`, the version installed on this machine. The user's Codex version is unknown.

## Diagnosis

### Failure 1: the briefing step wrote the wrong file

| Point | Status | Evidence |
|---|---|---|
| The session ended with the `done` marker although it had not read its skills | Confirmed by code reading | `workflow.py:1905-1909` runs `_artifact_problems` only when the status is `done`; a session without the marker gets another message (`headless.py`, `outcome`). `answer_excerpt` strips the marker from what the app shows, so its absence from the log proves nothing |
| The session knew the marker without reading the skill | Confirmed by code reading | `headless.py:236-250`: `contract()` states the result line but does not say to stop when the harness is unreadable |
| devteam does not notice an unreadable harness | Confirmed by code reading | `headless-run.json:92` runs `cmd /d /c exit 0`; `headless.py:1359-1386` treats exit 0 as ready |
| Codex could not read the harness on the user's machine | Likely | The session's own words, plus failure 2. No command output is in the log |
| Why it could not | Not established | See below |

How Codex grants reads on Windows (Codex source, and the sandbox logs here):

- The sandbox runs as separate Windows users. They read a profile folder only through an ACE for the group `CodexSandboxUsers`.
- `setup.rs` lists every top-level profile folder except `.ssh`, `.aws`, `.config` and similar. A background helper then grants read on each (`setup_provisioning.rs`, `spawn_read_acl_helper`, `run_read_acl_only`).
- The command does not wait for that helper. Here, the first `AppData` grant took 22 seconds (2026-10-14, 14:45:54 to 14:46:16 UTC).
- A folder whose root already has the ACE is skipped, whatever the state of its children.
- A profile folder that `~/.ssh/config` names a file in is never granted (`filter_ssh_config_dependency_roots`).

Candidate causes on the user's machine, all unproven:

| Candidate | For | Against |
|---|---|---|
| A. The `AppData` grant was interrupted. devteam's check ends its Job Object when the no-op exits (`headless.py:1417`, `1272-1279`; `plugins.py:818`), and the helper is started without leaving that job | The kill path is confirmed by reading. It would persist if Windows sets the root ACE before the children | That order was not verified. If the ACE comes last, the next command retries |
| B. The grant was still running | Matches a first run | Failure 2 came later |
| C. `~/.ssh/config` names a file under `AppData` | Explains a permanent failure | Not known for this user |
| D. The grant on `AppData` failed with an error | Codex logs it and continues | Not known for this user |
| E. Git Bash fails in the sandbox | 2.60.1 has no `with_git_bash`, so a bare `bash` could be WSL | Does not explain failed `Get-Content` reads |

The broad hypothesis, that the Windows sandbox cannot read the store or follow its links, does not hold in general. On this machine three Codex tool runs completed on 2026-12-27 with the elevated sandbox and link-mode binds. That store was under `C:\Users\admin\Developer`, not `%LOCALAPPDATA%`. The default store here carries an inherited read ACE for `CodexSandboxUsers`.

Not reproduced. `codex sandbox` was not run: each call refreshes the sandbox setup, which writes ACEs on the working folder and tries to write one on the user profile, and ACL changes were ruled out.

### Failure 2: the Logo Kit pre-run check

| Point | Status | Evidence |
|---|---|---|
| The final message had no `clarify-result` line | Confirmed by code reading | `clarify.py:303-305` is the only source of that sentence |
| devteam drops the session's explanation | Confirmed by code reading | `clarify_contract()` (`headless.py:253-267`) tells a failed check to say why and write no marker. `clarify_outcome` (`headless.py:953-974`) then returns only the generic sentence |
| Same access problem as failure 1 | Likely | Same store, same sandbox, same symptom; the dropped text would settle it |

### Failure 3: Resume

Confirmed by code reading.

- `RunsHistory.tsx:129,163` and `RunDetailHost.tsx:104` always send the workflow name, here `static-site`.
- `workflowIpc.ts:1626-1628` checks any name with `toolListed`, which lists only workflows of kind `tool` (`834-838`). A project workflow is always refused.
- `ApprovalPanel.tsx:57` sends no name, so resuming after an approval works.
- `runsHistory.test.tsx:218` expects the `static-site` name but mocks the bridge. `workflowIpc.test.ts` never passes a name, so the gap is untested.

### Fourth defect: resume after a harness update

Confirmed by code reading, not run. The failed step stored a protected-files baseline (`workflow.py:1864-1870`) whose links point at `versions/2.60.1`. An update that syncs the project to 2.61.0 changes those targets, and the next resume stops at `workflow.py:1872-1874` with "differ from when this run started". Fixing failure 3 alone would probably expose this one.

### Evidence needed from the user's machine

All read-only, in PowerShell:

1. `codex --version`
2. `icacls "$env:USERPROFILE\AppData"`, `icacls "$env:LOCALAPPDATA\dev-team-agents\core\versions"`, and the same for one `SKILL.md` inside. Look for `CodexSandboxUsers` with `(RX)`. Present on `AppData` but missing below supports A; missing everywhere supports C or D.
3. `Select-String -Path "$env:USERPROFILE\.codex\.sandbox\sandbox.*.log" -Pattern 'AppData for sandbox','read ACL run','ACE failed'`. A grant with no later "read ACL run completed" supports A or B.
4. `Select-String -Path "$env:USERPROFILE\.ssh\config" -Pattern 'AppData'`. A match supports C.

---

## Plan — Windows static-site: harness access, honest failures and resume

### Context
A user on native Windows with Codex hit a wrong briefing path, an unexplained pre-run check failure and a refused resume. The harness was probably unreadable from Codex's sandbox, and devteam neither detected nor reported it.

### Scope
**In scope:**
- Detect, before a model session, that the sandbox cannot read the bound core, and say so with a fix
- Stop devteam from ending Codex's read-grant helper
- A narrow way to restore read access to the core
- Tell sessions to stop when a skill or script they need is unreadable
- Show the reason a pre-run check gives
- Resume a project workflow from the app, including after a harness update

**Out of scope:**
- Weakening the sandbox, using the unelevated mode, or adding writable roots
- Any grant on the data store (`%APPDATA%\dev-team-agents\data`, which holds `secrets`)
- Claude Code or opencode unattended on native Windows, which stays refused
- Repairing runs whose baseline already drifted

### Approach
Detection comes first because it is right whatever the cause is. The sandbox check gains a second stage that reads one file of the bound core inside the sandbox, waiting a bounded time so the background grant can finish while the process is alive. If the read still fails, the step ends before any model session. The access fix is a read-only grant on `core` alone, applied only by an explicit command (Decision 2). Binding in copy mode was considered as the default and rejected: every Codex project would need a re-sync per update, and the step would still not detect the problem.

**Providers** (`ALL_PROVIDERS`: claude, opencode, codex)

| Change | claude | codex | opencode |
|---|---|---|---|
| Read probe and grant | Excluded: refused on native Windows; elsewhere its launch settings allow the core explicitly | In scope on Windows. Excluded on macOS and Linux, where its sandbox does not restrict reads | Excluded: no unattended mode |
| Contract wording, check reason | In scope | In scope | Shared code; no session to run |
| App resume, baseline after sync | In scope | In scope | In scope for sync; it cannot start a run |

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Get the four read-only outputs above from the user and record which candidate holds. Steps 2, 4, 5 and 6 do not depend on it | none | Low | A |
| 2 | Resume: resolve the name with `definitionOf`; a tool keeps the tool path, a project workflow takes the project path with repository and visibility, an unknown name is still refused. Test the handler with `static-site`, a tool and an unknown name | `app/src/main/workflowIpc.ts`, `app/test/workflowIpc.test.ts` | Low | A |
| 3 | Sandbox check: after the no-op, read one file of the bound core from inside the sandbox, from the same empty temporary folder, with a bounded wait. Pass the path so that spaces are safe. Skip it when the bind holds real copies. Do not end the job while the read helper runs, within the bound. Separate messages for "not set up" and "cannot read the harness". Cache a pass per core version | `scripts/lib/devteam/headless.py`, `headless-run.json`, `tests/test_headless.py`, `tests/test_windows_tool_runs.py` | High | A |
| 4 | Contracts: both say that an unreadable skill or script named by the command ends the session with the reason and no marker, never a guessed path. Same rule in the canonical section and the pre-run reference | `headless.py`, `skills/shared/interaction-patterns/SKILL.md`, `references/pre-run-check.md`, `tests/test_headless.py` | Low | B |
| 5 | Pre-run check reason: carry the redacted, bounded excerpt (`answer_excerpt`) as an additive `answer` key on a failed `clarify-end`, and show it in the form as the tool's words | `headless.py`, `clarify.py`, their tests, app event parser, form and i18n (en, pt-BR) | Medium | B |
| 6 | Baseline after sync: when `bind` or `sync` moves a project with an unfinished run, compare with the stored baseline before the first write. No drift: store a new baseline after the bind. Drift: leave it, so the resume still refuses | `workflow.py`, `bind.py`, `tests/test_workflow.py`, bind tests over `ALL_PROVIDERS` | High | B |
| 7 | Access fix per Decision 2: a check and an explicit repair that grant `CodexSandboxUsers` read and execute on `core` only. It refuses any path outside `core`, needs no elevation, and is named in the message of step 3 | `doctor.py` or `headless.py`, `cli.py`, tests | High | C |
| 8 | Native Windows verification with a store under `%LOCALAPPDATA%` and a project path with a space: the probe passes, the probe fails when the grant is missing, the secrets folder gets no new grant, and one `static-site` run passes the briefing step. Needs approval for a model session and for ACL changes on a test store | test machine | Medium | --- |
| 9 | Docs: new ADR for harness read access on Windows; amend ADR-0073 (check, baseline) and ADR-0120 (`answer`); wiki page on Codex read grants; CHANGELOG, README and README.pt-BR; `CLAUDE-md/cli.md` if a command is added | `docs/`, `CHANGELOG.md`, `README*.md`, `CLAUDE-md/` | Medium | --- |
| 10 | Scoped review: `backend-reviewer` and `frontend-reviewer` (the diff covers both), `security-specialist` and `software-architect` in parallel; apply in-scope findings; run `agent-lint`, `size-limits`, `orphan-skill-scan`, `canonical-facts` and the scoped tests; at most one re-review | touched files | Medium | --- |

Steps 3, 4 and 5 all edit `headless.py`, so 4 and 5 wait for 3 and go to one agent. Step 6 can run beside them.

### Risks & Dependencies
- **Risk:** the cause on the user's machine is none of A to D. **Mitigation:** step 3 reports it clearly in every case; step 7 waits for step 1.
- **Risk:** the probe delays every first run. **Mitigation:** it returns on the first successful read and is cached.
- **Risk:** refreshing the baseline hides tampering. **Mitigation:** only after a clean comparison, only from devteam's own bind, with a security review.
- **Risk:** the grant reaches secrets. **Mitigation:** it is limited to `core`; `data` is a separate tree. Codex's own grant on `AppData` may already make `data` readable to its sandbox, which this plan does not change (Decision 4).
- **Depends on:** a branch from `origin/main`. Local `main` is 59 commits behind and 7 ahead, with unrelated uncommitted changes.
- **Assumption:** the update synced this project to 2.61.0.

### Definition of Done
- [ ] An unreadable core ends the step or check before a model session, naming the problem and the fix
- [ ] Resume works for `static-site` and for tools from the run list and the run detail
- [ ] A run interrupted before a harness update resumes after it when nothing else changed
- [ ] A failed pre-run check shows the tool's reason, redacted
- [ ] No new write access, and no new grant on the data store
- [ ] Scoped tests pass; provider tests iterate `ALL_PROVIDERS`
- [ ] Docs updated; ADR accepted
- [ ] Scoped review returned and its fixes landed


## Spawn list

| Agent | Steps | Files | Par. | Depends on |
|---|---|---|---|---|
| frontend-developer | 2 | `app/src/main/workflowIpc.ts` and its test | A | none |
| backend-developer (1) | 3, then 4 and 5 (CLI side) | `headless.py`, `headless-run.json`, `clarify.py`, skill files, tests | A, then B | none |
| backend-developer (2) | 6 | `workflow.py`, `bind.py`, tests | B | none |
| frontend-developer | 5 (app side) | event parser, form, i18n | after 5 (CLI) | event shape |
| backend-developer (1) | 7 | `doctor.py` or `headless.py`, `cli.py`, tests | C | 1, 3, Decision 2 |
| technical-writer | 9 | docs | --- | 2 to 8 |
| Reviewers | 10 | diff | --- | all |
