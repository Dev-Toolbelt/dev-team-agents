# ADR-0137: Codex sandbox read access to the devteam harness on Windows is probed before a session

**Date:** 2026-12-28  
**Status:** Accepted  
**Deciders:** project maintainer  
**Amends:** [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md) (§ 6 the read stage of the Windows sandbox check; § 3 the baseline after a bind, amendments of 2026-12-28)  
**Amended:** 2026-12-29 (decision 6 is built and covers the two working folders; the messages of decision 4 name it; the app's Repair access button); 2026-12-30 (no message offers starting a run without the check; the probe folder's permissions)  
**Applies to:** `scripts/lib/devteam/sandbox_access.py`, `scripts/lib/devteam/headless.py`, `scripts/lib/devteam/headless-run.json`, `scripts/lib/devteam/workflow.py`, `scripts/lib/devteam/clarify.py`, `scripts/lib/devteam/plugins.py`, `app/src/main/ipc.ts`, `app/src/renderer/RepairAccess.tsx`

## Context

On native Windows a workflow step that runs under Codex executes in Codex's sandbox. The sandbox runs as
separate Windows users, and they read a profile folder only through an ACE for the group
`CodexSandboxUsers`. Codex grants that read access in a background helper that the setup command does
not wait for (ADR-0073 § 6, 2026-12-27 amendment, and the wiki entry `windows/codex-sandbox-read-grants.md`).

A user on Windows ran the **Logo Kit** and **Static site** workflows. The briefing step wrote a file at the
wrong path, the pre-run check failed with no reason, and a resume was refused. The likely cause was that
the sandbox could not read the bound devteam core. devteam did not detect that: its sandbox check ran a
no-op that exited 0, and the check's Job Object was ended as soon as the no-op returned. That can end the
Codex helper that grants the read access while it is still working.

Facts on Codex 0.175.0, Windows, observed on the maintainer's machine:

- `codex sandbox -- fc.exe /b` receives paths with spaces, `&`, `^`, `%` and parentheses unchanged, and its
  exit code comes back as the exit code of the sandboxed process: 0 when the file can be read, 2 when it is
  missing or unreadable.
- A read probe passed in about 2.5 seconds on a project bound with links. On a core the sandbox could not
  read, it failed at about 90 seconds with the harness message, and no model session was started.
- `devteam bind --mode copy` made the harness readable inside the sandbox. The core stayed unreadable.
- Two `codex-windows-sandbox-setup.exe` processes join each check's Job Object, so ending the job can reach
  Codex's grant helper.

Not established, and not part of this decision: whether ending the job midway leaves the access missing for
good, and what caused the failure on the affected user's machine. The affected user's evidence has not been
collected (the four read-only checks of `docs/development/plan-windows-harness-access.md` § Evidence needed).

Forces:
- A cause that devteam cannot yet name still has to be reported before a model session starts, with the
  fix the user can run.
- The sandbox must stay the bounded one. The unelevated mode, no sandbox, and any new writable root are out
  of scope.
- devteam changes access only on `core`, the two working folders and read-attributes on their parents (decision 6). Nothing else in the user's data store, which holds `secrets` (ADR-0010), is changed.
- A first run must not wait for the grant longer than it needs to, and a pass must not be checked again for
  every step.

## Decision

1. **A second stage of the Windows sandbox check reads the core from inside the sandbox.** After the
   sandboxed no-op (`sandbox_check` in `headless-run.json`), when the project reaches devteam's core through
   a link, the Codex entry runs `fc.exe /b <file> <file>` on one core file (`SKILL.md` of the shared
   project-context skill). The read runs from a new, empty, private temporary folder, never the project and
   never the home folder. `fc.exe` is called directly, not through `cmd.exe`, which would parse `&`, `^` and
   `%` in a path.

2. **The read is bounded and retried.** It runs every `retry_seconds` (5) until it exits 0 or `wait_seconds`
   (90) have passed. It returns on the first success, so a readable link bind passes in about 2.5 seconds.
   `should_stop` is polled throughout.

3. **On a pass, every probe is held until the model session is over.** One readable file does not prove that
   the whole core is granted, so `run_command` keeps the probes' Job Objects open for as long as the session
   runs (`keep`) and ends them on every way out. A grant helper that the tool started in the background is
   then not ended by devteam mid-grant. A failed or stopped check ends its probes at once (`_close_probes`).

4. **Three different outcomes, each with its fix.** "The tool's sandbox is not set up" (the no-op failed),
   "the tool's sandbox cannot read the devteam harness" (the read stage did not pass) and "this project's link
   to the devteam harness does not lead to it" (a link with no harness file behind it, found before any read;
   `_harness_broken` in `headless.py`) are separate messages. The third one's fix is `devteam sync` in the
   project folder, or, for a pre-run check, starting the run without the check.
   The read message names the folder it could not read. Its first fix is `devteam store access --repair`
   (decision 6). For a step, the alternative is `devteam bind --mode copy`, which keeps a copy of the harness
   inside the project, where the sandbox can read it. For a pre-run check, the
   message names `devteam store access --repair` and then starting the run again. It does not offer starting the run without the check.
   Copy mode applies only to a run in a bound project.

   **The repair also covers the two working folders.** A pre-run check and a tool run with no project work there. The boundary and the reason are in decision 6.

5. **A pass is cached, a failure never is.** A pass is kept for the process, per launcher, rule and core
   file. A copy bind, which holds real files inside the project, is not probed for a link.

6. **Restoring read access to `core` is an explicit command, `devteam store access`** (built 2026-12-29).

   - Without a flag it reads the access lists and writes nothing. `--repair` grants, then verifies. It takes
     no path. Its targets are `core`, the two working folders and read-attributes on their parents (boundary below).
   - **Refusals.** A `core` that is missing, is a link or a junction, resolves to a network path, or equals,
     contains or lies inside the data store (resolved paths): the active one, and the platform's default one
     whatever `DEVTEAM_HOME` says. `--repair` also refuses, before any write, a `core` with no current version
     whose harness file it could read afterwards.
   - **No extra gate.** `--repair` is refused only in an unattended run (`DEVTEAM_UNATTENDED_RUN=1`). The grant
     is read-only, on public harness files, and an agent outside a sandbox could call `icacls` itself, so an
     approval rule would protect nothing. Nothing calls the command: not `bind`, `sync`, `update`, `doctor` or
     a workflow.
   - **The grant.** `icacls <core> /grant *<SID>:(OI)(CI)(RX)`, by the System32 path, without a shell. The
     SID is that of this computer's local group named by `sandbox_check.win.group` in `headless-run.json`; a
     domain account of the same name does not count, and devteam never creates the group. Nothing is written
     when `core` already gives the group that access, or more. Only the exit code of `icacls` is read.
   - **A deny entry is never removed or outranked.** `icacls /grant` drops the group's own explicit deny
     entry, and the explicit allow it adds outranks a deny inherited from a parent. So when `core` has any deny
     for the group and lacks the access, nothing is granted and the command says so. A failed or timed-out
     `icacls` is followed by a re-read of `core`, and `changed` reports what is there.
   - **Working folders.** The same command checks `tool-clarify`, `tool-outputs` and their parents. The tool-folder grant is refused on a link, a hard link, more than 200,000 items, or a deny from any identity that overlaps the rights granted (a generic write deny counts); `core` is still repaired. The reasons are `no-grant` on a working folder or `core`, and `no-attributes` on a parent. `--repair` holds each parent and both folders open from before the first grant until the last check, so none can be swapped for a link, and briefly creates delete-on-close `.devteam-access-*` files in the two folders. It also creates the two folders and this machine's folder when missing. The result carries them in `tool_folders` (`state`, `paths`, `changed`, `problems`, `problem_count`). The top-level `changed` and `problems` cover `core` only.
   - **Boundary.** The repair changes `core`, the two working folders and read-attributes on their parents, and nothing else in the data store. The parents need read-attributes because a pre-run check and a tool run with no project work in the working folders, and a sandbox that cannot read the parents does not stay in them. Sandbox tests on throwaway folders (Codex 0.175.0): read and execute on a working folder alone failed 3 of 3; with read-attributes on `data`, `machines` and the machine's folder it worked 3 of 3; a file under `secrets` and a listing of `data` stayed unreadable, which is intended. Every path component needs its attributes readable, through its own access list or its parent's list. A deny of the group, or of any identity the grant would outrank, on a working folder or a parent stops that grant, as on `core`.
   - **Subfolders.** Every file and folder under `core` is checked, without following links or junctions. One
     that does not inherit the access, or carries a deny, is listed and success is not claimed. devteam
     changes neither.
   - **Verification.** `--repair` reports success only after the sandbox read one core file, with the probe
     and bounds of decisions 1 and 2. Success covers a read of a file in `core` and a read from inside each working folder (decision 7). After a successful read the command waits,
     at most `wait_seconds`, for the other processes of the probes' Job Objects to end before closing them, so
     that it does not end a grant Codex started. States: `already-readable`, `repaired`, `unreadable`,
     `unverified` (the tool cannot be launched), `not-set-up`, `not-applicable`, `failed`. The
     check alone reports `granted` or `missing`: it starts no program, because a sandbox call makes Codex
     write access entries of its own. Exit 0 for `granted`, `already-readable`, `repaired` and
     `not-applicable`; exit 1 otherwise.

   | Provider | Applies | Why |
   |----------|---------|-----|
   | codex | Windows only | Its sandbox users read a profile folder through the group. Its sandbox on macOS and Linux does not restrict reads |
   | claude | No | Refused unattended on native Windows; elsewhere its launch settings allow the core explicitly |
   | opencode | No | Its bounded mode refuses the shell commands devteam needs, so it runs no workflow |

7. **A third stage reads a file from inside the working folder.** It runs only on Codex on Windows, as `folder_read` in the `sandbox_check` of `headless-run.json`, and only when the session's folder is a pre-run check's folder (`tool-clarify`) or the folder of a run with no project (`tool-outputs`). It runs after the earlier stages have passed or were skipped. The program is Windows PowerShell started in that folder. It exits 0 only when the folder is not a drive root and the file reads, else 3. A plain absolute read does not show the failure, because the fallback to `C:\` is what fails. Bounds: `wait_seconds` 90 and `retry_seconds` 5, as the core stage; `should_stop` is polled. Cache: a pass is kept per launcher, rule, core file and working folder for this process, a failure never. On failure the message names the folder and the reason, then `devteam store access --repair`, then starting the run again for a check or resuming for a step. The outcome carries `repair: store-access`. A working path holding `[` or `]` fails at once with its own message and no `repair` field, because Windows PowerShell reads those as a pattern; `--repair` refuses the tool folders there, and the read-only check does not report it.

**Amended 2026-12-30.** No message offers starting the run without the check; a broken link in a check names the installation to verify, then checking again.

**Amended 2026-12-30 (folder permissions).** The probe leaf of decision 6 is made by `jsonio.mkdir_run_folder`, as run and check folders are: mode 0700 on POSIX, the parent's access list on Windows (ADR-0092, amendment of the same date).

### Amendment 2026-12-29: cause on the affected machine, and the working folders

- **Cause established on the affected machine.** Its `%LOCALAPPDATA%\dev-team-agents` and `%APPDATA%\dev-team-agents` folders have inheritance off. Only SYSTEM, Administrators and the user keep access, so the group's grant on `AppData` never reaches them. Nearly every program folder in its AppData is the same (Google, Docker, Code, npm and others), so devteam did not cause it. Who turned inheritance off is not known.
- **Result on that machine.** On 2.63.0-dev.1 the check stopped before the session and named the folder. After `devteam store access --repair`, a later run reported `already-readable` for `core` (Codex 0.179.0, Windows build 26300). A project run and the tool-folder repair have not been confirmed there.
- **Decision 6 now covers the working folders** (`tool-clarify` and `tool-outputs`), as described in decision 6. The app shows a **Repair access** button on the tool screen's pre-run check section and in the "run failed" alert. It asks for confirmation, lists the folders it cannot fix, then runs the same command. It never runs on its own, it has a 15-minute limit, and it reports the outcome as a toast if the user has left the screen. The app runs the command as a gated command, under the name `store access`.
- **Evidence (2026-12-29, Codex 0.175.0, throwaway store with the affected machine's access lists).** The pre-run check stopped before the session with its reason. `--repair` took 9 seconds. Afterwards a real pre-run check with no project returned its questions, and a real no-project Design system run completed and wrote both files. Only the machine's folder (its attributes) and the two working folders gained access.
- **Cost on healthy Windows machines.** The extra read probe adds about 3.6 seconds to the first probe pair (measured on the maintainer's machine).
- **Not yet confirmed:** the working-folder repair on the affected machine. It was tested on throwaway folders only.- **Failures the repair can address** carry the additive field `"repair": "store-access"` on the `clarify-end` line, on the failed `step` event, on `end`, and on the failed step entry of the run record.

## Rationale

Detection comes first, because the check reports the same failure whatever the cause is. A check that only
ran a no-op could not tell a missing setup from a missing read grant, and it ended the helper that was still
making the grant.

The read is a file the sandbox must open, not a directory listing, because that is the access a model
session needs. `fc.exe` takes paths as plain arguments and returns the exit code the probe relies on, so the
verdict is the sandbox's own. The 90 seconds is the
configured limit (`wait_seconds` in `headless-run.json`), so an unreadable core fails at about 90 seconds;
that a grant completes within it is not established.

Holding the probes until the session ends is the change that protects the grant from devteam's own cleanup. It
costs nothing on a readable link bind, which returns on the first pass.

The repair changes `core`, the two working folders and read-attributes on their parents (decision 6). That is
enough for a run in a project, and for a pre-run check or a run with no project when the sandbox can read those parents. It does not reach the rest of the data store. Copy mode
stays as the alternative for a project run: it was observed to work, the user already knows it, and it needs no
ACL write.

Keeping the grant explicit follows the plan's Decision 2. An automatic ACL write on a user's profile, made
during a bind, would be a change the user did not ask for, and it would be the first write devteam makes
there.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Copy mode as the default bind for every Codex project | Each update would need a re-sync per project, and the failure would still go undetected, so it would not fix the cause |
| Unelevated sandbox mode, no sandbox, or a new writable root | Weakens a control that only the user's Codex manages; out of scope for this plan |
| A grant on the whole data store (`%APPDATA%\dev-team-agents\data`, with `secrets`) | Out of scope; the store holds credential data, and whether Codex's own grant on `AppData` already reaches it is a separate security question (plan Decision 4) |
| Moving the working folders out of the data store | Worked 2 of 2 in the sandbox tests, but it changes the app's folder contract, the history of old runs, and where existing outputs are found; rejected |
| Turning inheritance on again for the affected machine's `dev-team-agents` folders | Would let Codex's grant on `AppData` reach `data` and `secrets`, the credential store, which is the exposure this ADR avoids; rejected |
| An automatic repair at bind or run time | An ACL write on the user's profile that the user did not ask for; the repair is explicit (decision 6) |
| A single no-op with no read stage | Passes while a read grant is still in progress; a first run can pass the check and still fail its briefing step |
| A read probe through `cmd.exe` (`type`, `dir`) | `cmd.exe` parses `&`, `^` and `%` in a path, which the project's paths may hold |
| Ending each probe's Job Object as soon as it exits | This is the behavior that may end the grant helper mid-grant; holding it until the session ends is decision 3 |

## Open Decisions

- Whether ending a probe's Job Object midway leaves the read access missing for good. Not established; the
  change above only stops devteam from doing it while a passed check's session runs.
- Who turned inheritance off on the affected machine's `dev-team-agents` folders. Not known; devteam did not cause it.
- Whether a project run and the tool-folder repair work on the affected machine. Not confirmed yet.
- Whether 90 seconds covers the grant in every case. Observed: about 22 seconds for the first `AppData` grant
  on the maintainer's machine; not measured on a machine where it is slower.

## Consequences

### Positive
- An unreadable `core` ends the step or check before a model session, with the folder and a fix, instead of
  a session that guesses.
- A readable link bind pays about 2.5 seconds once, then nothing for the rest of the process.
- The probe's verdict comes from the sandbox that runs the session, so it covers the failure the session would hit.

### Negative
- A first run of a Codex workflow on Windows can wait up to 90 seconds when the core is unreadable, before the message appears.
- The repair writes an access entry on a folder of the user's profile, which devteam did nowhere else.
- Limits: a hard link created between the walk and the grant is not caught. The `core` grant holds no handles and runs no hard-link walk.
- A pre-run check or a tool run with no project can still fail when the sandbox cannot read the ancestors of its
  folder (decision 6). If the repair does not report success, verify the installation and check again. **Amended 2026-12-30.** No message offers starting the run without the check.
- The affected machine's cause is established (dated 2026-12-29, Consequences below): its `dev-team-agents` folders in `%LOCALAPPDATA%` and `%APPDATA%` have inheritance off. The repair and copy mode still remedy the effect; they do not change the inheritance.
- Copy mode has costs. Every `sync` moves the existing copies to quarantine without comparing their content,
  and nothing empties the quarantine: measured on a Codex-only
  test project with no version change, 1,147 files (13 MiB) after one sync and 2,384 (31 MiB) after two.
  `devteam update` syncs every project, so the cost repeats on each update.
- Copied hooks and skills sit in the project folder the sandbox may write. The protected-files check covers
  them only within a workflow run.
- `devteam bind` without `--mode` on a copy project returns it to links and now warns (ADR-0073 § 3, amendment
  of 2026-12-28).
- Copy mode does not help a pre-run check or a tool run with no project (decision 4).

### Neutral
- `fc.exe` is a Windows program; the check exists only where `sandbox_check` maps `win`.
- A copy bind is not probed for a link, because it holds the real files the sandbox would read.

## References

- ADR-0073 § 6, amended 2026-12-28 (read check and the baseline after a bind)
- `docs/development/plan-windows-harness-access.md`
- `docs/wiki/windows/codex-sandbox-read-grants.md`
