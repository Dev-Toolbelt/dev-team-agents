# Codex grants its sandbox users read access to a profile folder in a background helper, so devteam's check must wait for it

**Origin:** Windows static-site and Logo Kit runs under Codex, and the sandbox check of ADR-0135 | 2026-12-28
**Tags:** codex sandbox, CodexSandboxUsers, Windows read ACL, fc.exe, sandbox_check, Job Object, bind --mode copy, icacls, harness readable, read grant

> A Codex sandbox on Windows cannot read a devteam core folder until Codex's background helper has granted it, and that grant is not finished when the sandbox command returns. Ending the check's Job Object early can end the helper.

---

## What it is

On native Windows, Codex runs a command in its sandbox as a separate Windows user. That user is in the group
`CodexSandboxUsers`. It reads a folder in the user's profile only through an ACE for that group. Codex sets
the ACE with a helper process it starts in the background. The command that starts the sandbox does not wait
for the helper.

devteam's pre-session check runs a sandboxed no-op. The no-op can exit 0 before the grant exists, so the
check alone does not show that the sandbox can read the harness.

## How it works

Observed on the maintainer's machine, Codex 0.175.0, Windows, elevated sandbox:

- `codex sandbox -- fc.exe /b <file> <file>` passes paths with spaces, `&`, `^`, `%` and parentheses through
  unchanged and returns the exit code: 0 when the file opens, 2 when it is missing or unreadable.
- A check on a project bound with links passed in about 2.5 seconds. On a core the sandbox could not read, it
  failed at about 90 seconds with the harness message, and no session started.
- `devteam bind --mode copy` made the harness readable inside the sandbox. The core folder stayed unreadable.
- The sandbox logs show the first grant on `AppData` took about 22 seconds, from the grant's start to its
  "completed" line (2026-10-14). The default store on this machine has an inherited read ACE for
  `CodexSandboxUsers`.
- Two `codex-windows-sandbox-setup.exe` processes join each check's Job Object.

Read in Codex's source at tag `rust-v0.175.0`, recorded in the plan and not re-read in this session. Verify
before relying on the names:

- `setup.rs` lists every top-level profile folder except the dot folders such as `.ssh`, `.aws` and `.config`.
- `setup_provisioning.rs` starts a read-ACL helper (`spawn_read_acl_helper`, `run_read_acl_only`) and does not
  wait for it.
- A folder whose root already has the ACE is skipped, whatever the state of its children.
- A profile folder that `~/.ssh/config` names a file in is never granted (`filter_ssh_config_dependency_roots`).

## Gotchas

- A passing no-op does not prove the grant. devteam's check reads one core file inside the sandbox, every 5
  seconds for up to 90 seconds. On a failure every probe's Job Object is ended at once. On a pass the probes stay
  open until the model session ends (ADR-0135, decision 3).
- Ending a Job Object midway may end Codex's helper. Whether that leaves the access missing for good is not
  established, and this page does not say it does.
- The 90 seconds is the configured limit (`wait_seconds` in `headless-run.json`), so an unreadable core fails
  at about 90 seconds. That a grant completes within it is not established.
- A copy bind copies the harness into the project, where the sandbox can read it. That was observed to work;
  it does not change the core's readability.
- The cause on the affected user's machine is not established. The four read-only checks in
  `docs/development/plan-windows-harness-access.md` § Evidence needed were not returned.
- `devteam store access` checks the group's read access to `core`; `--repair` adds it and verifies with a
  sandbox read (ADR-0135, decision 6). With the group's access removed from a throwaway store, `--repair` took
  about 3 seconds, the read included.
- `icacls /grant` removes an explicit deny entry of the same account. Observed on Windows 10, 2026-12-29. The
  explicit allow it adds also outranks a deny inherited from a parent. The repair therefore grants nothing when
  `core` carries any deny for the group.
- A readable `core` is not enough for a pre-run check or a tool run with no project, which work in a folder
  under the data store. When the sandbox cannot read that folder's parents, Codex grants the folder itself, yet
  Windows PowerShell inside the sandbox falls back to `C:\` and finds no file. Codex 0.175.0: 4 of 4 sessions
  failed under a blocked data folder, 4 of 4 succeeded under a readable parent. `store access` does not cover
  this and devteam grants nothing on the data store: run the tool in a project whose folder the sandbox can
  read, without the check.
- A folder under `core` with inheritance turned off does not receive the grant. The command lists it.
- `icacls` output is in the system's language. Compare SIDs through the Win32 API instead of parsing it.

## References

- `docs/development/adrs/0135-codex-sandbox-read-access-to-the-devteam-harness-on-windows-is-probed-before-a.md`
- `scripts/lib/devteam/headless.py` (`_sandbox_ready`, `_wait_for_harness`, `_harness_unreadable`)
- `scripts/lib/devteam/headless-run.json` (`sandbox_check.read` and `group` for Codex on `win`)
- `scripts/lib/devteam/sandbox_access.py`
- `docs/wiki/windows/git-bash-children-escape-taskkill.md` (why a Job Object is the tool that ends a process tree)
