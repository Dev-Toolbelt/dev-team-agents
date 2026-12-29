# ADR-0137: Codex sandbox read access to the devteam harness on Windows is probed before a session

**Date:** 2026-12-28  
**Status:** Accepted  
**Deciders:** project maintainer  
**Amends:** [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md) (§ 6 the read stage of the Windows sandbox check; § 3 the baseline after a bind, amendments of 2026-12-28)  
**Amended:** 2026-12-29 (decision 6 is built; the messages of decision 4 name it)  
**Applies to:** `scripts/lib/devteam/sandbox_access.py`, `scripts/lib/devteam/headless.py`, `scripts/lib/devteam/headless-run.json`, `scripts/lib/devteam/plugins.py`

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
- devteam must not change ACLs on the user's data store, which holds `secrets` (ADR-0010).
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
   inside the project, where the sandbox can read it. For a pre-run check, the alternative is to start the
   run without the check, because a check runs in its own temporary folder and re-binding does not change it.
   Copy mode applies only to a run in a bound project.

   **The repair is a complete fix for a run in a project, not for a pre-run check or a tool run with no
   project.** Those two work in a folder under the data store. When the sandbox cannot read that folder's
   parents, Codex grants the folder itself, yet Windows PowerShell inside the sandbox falls back to `C:\` and
   finds no file, so the session fails although `core` is readable. Observed with Codex 0.175.0: 4 of 4 such
   sessions failed under a blocked data folder and 4 of 4 succeeded under a readable parent. The way out is to
   run the tool in a project whose folder the sandbox can read, without the check. devteam grants nothing on
   the data store.

5. **A pass is cached, a failure never is.** A pass is kept for the process, per launcher, rule and core
   file. A copy bind, which holds real files inside the project, is not probed for a link.

6. **Restoring read access to `core` is an explicit command, `devteam store access`** (built 2026-12-29).

   - Without a flag it reads the access lists and writes nothing. `--repair` grants, then verifies. It takes
     no path: the only target is the active store's `core`.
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
   - **Subfolders.** Every file and folder under `core` is checked, without following links or junctions. One
     that does not inherit the access, or carries a deny, is listed and success is not claimed. devteam
     changes neither.
   - **Verification.** `--repair` reports success only after the sandbox read one core file, with the probe
     and bounds of decisions 1 and 2. Success covers `core` only. After a successful read the command waits,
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

The repair changes one folder, once, and is enough for a run in a project whose folder the sandbox can read. It
does not reach the data store, where a pre-run check and a tool run with no project work (decision 4). Copy mode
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
| A grant on the data store (`%APPDATA%\dev-team-agents\data`, with `secrets`) | Out of scope; the store holds credential data, and whether Codex's own grant on `AppData` already reaches it is a separate security question (plan Decision 4) |
| An automatic repair at bind or run time | An ACL write on the user's profile that the user did not ask for; the repair is explicit (decision 6) |
| A single no-op with no read stage | Passes while a read grant is still in progress; a first run can pass the check and still fail its briefing step |
| A read probe through `cmd.exe` (`type`, `dir`) | `cmd.exe` parses `&`, `^` and `%` in a path, which the project's paths may hold |
| Ending each probe's Job Object as soon as it exits | This is the behavior that may end the grant helper mid-grant; holding it until the session ends is decision 3 |

## Open Decisions

- Whether ending a probe's Job Object midway leaves the read access missing for good. Not established; the
  change above only stops devteam from doing it while a passed check's session runs.
- The cause on the affected user's machine. The four read-only checks in the plan have not been returned.
- Whether 90 seconds covers the grant in every case. Observed: about 22 seconds for the first `AppData` grant
  on the maintainer's machine; not measured on a machine where it is slower.
- An unreadable data folder, which fails a pre-run check and a tool run with no project, is not detected
  before a session: the read check reads `core` only. A probe for it is not decided.

## Consequences

### Positive
- An unreadable `core` ends the step or check before a model session, with the folder and a fix, instead of
  a session that guesses.
- A readable link bind pays about 2.5 seconds once, then nothing for the rest of the process.
- The probe's verdict comes from the sandbox that runs the session, so it covers the failure the session would hit.

### Negative
- A first run of a Codex workflow on Windows can wait up to 90 seconds when the core is unreadable, before the message appears.
- The repair writes an access entry on a folder of the user's profile, which devteam did nowhere else.
- A pre-run check and a tool run with no project can still fail after a successful repair, when the sandbox
  cannot read the parents of their folder under the data store (decision 4).
- The cause remains unknown on the affected machine, so the repair and copy mode are remedies for the effect, not a diagnosis.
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
