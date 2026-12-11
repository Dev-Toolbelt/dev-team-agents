**Status:** Approved — 2026-12-11, by the user, run under autopilot (local commits only) on branch
`fix/windows-machine-identity`. Decisions: D1 plan approved **with** `devteam machine adopt <id>`;
D2 a **new ADR** amends ADR-0013 (ADR-0013 is not edited in place); D3 implement now, without waiting
for the affected user's diagnostic output.

## Plan — Stable machine identity across the app and the terminal on Windows

### Context
At 2.55.2, Windows users whose PC name has lower-case letters or is longer than 15 characters get
signed out, and their project list empties. `machine_host()` (`scripts/lib/devteam/paths.py:371`)
reads `DEVTEAM_HOSTNAME`, then `COMPUTERNAME`, then `HOSTNAME`, then `socket.gethostname()`. The
desktop app's environment allowlist (`app/src/cli/invoke.ts:138`, `PASS_THROUGH_ENV`) does not pass
`COMPUTERNAME`, so from the app the CLI falls back to `socket.gethostname()` (the DNS host name,
original case, no 15-character limit), while a terminal or a provider hook reads `%COMPUTERNAME%`
(NetBIOS name, upper case, truncated to 15). The exact, case-sensitive comparison at
`paths.py:427` then re-issues the machine id, and every machine-local record — the project registry,
`account-session.json`, `entitlement.json`, locks and the DPAPI refresh token under
`machines/<id>/` — is left behind in a subtree nothing reads. Since v2.55.0 (`dc0af42`) every
`auth status` with a due refresh takes the store lock, which creates the id, so opening the app is
enough to trigger the switch. Nothing is deleted. CI never hit it because the test fixture pins
`DEVTEAM_HOSTNAME` (`tests/devteam_support.py`).

### Scope
**In scope:**
- `paths.py`: match the recorded host against this machine's aliases, case-insensitively; record an
  env-independent `created_on` (`socket.gethostname()`)
- `machine-id` record: a `previous` list of `{id, host, replaced_at}` when re-issuing (additive)
- `doctor`: for each other subtree, report its project count and whether it holds a session, and
  point at the recovery
- New command `devteam machine adopt <id>`: points `machine-id` at an existing subtree, refuses an id
  with no subtree, deletes nothing, writes under the store lock and atomically, supports `--json`
- App: add `DEVTEAM_HOSTNAME` to `PASS_THROUGH_ENV`
- Tests for every case below, across `ALL_PROVIDERS`
- Docs: new ADR, wiki entry, correction of the store wiki entry, CLI docs, README / README.pt-BR,
  CHANGELOG

**Out of scope:**
- Moving or merging old subtrees automatically
- Copying sessions between subtrees
- Changing the roaming-profile placement from ADR-0007
- Any other variable on the app's allowlist

### Approach
Fix the comparison in the CLI rather than relying on the caller's environment. This machine's alias
set is `socket.gethostname()`, its short form before the first dot, `COMPUTERNAME` and `HOSTNAME`,
all casefolded. The recorded host is this machine when it is in that set. `DEVTEAM_HOSTNAME`, when
set, stays the only value used. New records store `socket.gethostname()`.

Rejected: adding only `COMPUTERNAME` to the app's allowlist. It fixes this one case, but any caller
with a reduced environment (installer envs, provider hook runners) brings the bug back, and stores
already damaged need a supported recovery path — hence `adopt`.

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | New ADR "Machine identity matches this host by alias, case-insensitively", amending ADR-0013's "One store, two machines" risk row, with its index row (`software-architect`, via `new-adr.sh`) | `docs/development/adrs/NNNN-*.md`, `docs/development/adrs/README.md`, ADR-0013 (Amended-by note only) | Low | A |
| 2 | `machine_host_aliases()`; casefolded alias match; env-independent `created_on`; `previous` list on re-issue; `doctor` subtree report; `devteam machine adopt` with locked atomic write and `--json` (`backend-developer`) | `scripts/lib/devteam/paths.py`, `doctor.py`, `cli.py` | Medium | A |
| 3 | Add `DEVTEAM_HOSTNAME` to `PASS_THROUGH_ENV` (`frontend-developer`) | `app/src/cli/invoke.ts` | Low | A |
| 4 | Python tests (`backend-test-specialist`): `JOAO-PC` vs `Joao-PC` give one id; NetBIOS truncation to 15; FQDN vs short name; app allowlisted env vs full terminal env, per provider in `ALL_PROVIDERS`, give one id; `auth status` with a due refresh keeps the session under that mismatch; `previous` list; `adopt` refuses an unknown id or a missing subtree and never deletes; `--json` shape (`tests/test_json_contract.py`). Unpinned tests drop `DEVTEAM_HOSTNAME` explicitly | `tests/test_machine_layout.py`, `tests/test_auth_*.py`, `tests/devteam_support.py` | Medium | B |
| 5 | App test (`frontend-test-specialist`): `childEnvironment` forwards `DEVTEAM_HOSTNAME` on win32 with case-insensitive lookup | `app/test/**/invoke*.test.ts` | Low | B |
| 6 | Docs (`technical-writer`): `docs/wiki/windows/computername-is-not-the-dns-hostname.md` plus its index row; correct `docs/wiki/store/machine-identity-in-roaming-profile.md`; `CLAUDE-md/cli.md` command table; README and README.pt-BR; CHANGELOG (CLI patch and app patch) | listed files | Low | B |
| 7 | Scoped review: `backend-reviewer` + `frontend-reviewer`, `security-specialist`, `software-architect`; then `agent-lint.sh`, `size-limits.sh`, `canonical-facts.py` and scoped tests; at most one re-review | diff only | Medium | C |

### Provider parity (`ALL_PROVIDERS`: `claude`, `opencode`, `codex`)
- All three are affected the same way: each runs hooks that call the CLI with the user's full shell
  environment, where `COMPUTERNAME` is present, so each is the "terminal side" that flips the id
  against the app.
- The fix lives in shared CLI code and the app; no render, installer or hook-wiring change is needed.
  Step 4 iterates `ALL_PROVIDERS` with a per-provider env fixture, so a provider added later fails
  until it gets a case. `providers._installer_env` (reduced env) is covered too.

### Recovery for an affected machine (until the fix ships)
Close the app and every Claude Code / opencode / Codex session; back up `machine-id`; `setx
DEVTEAM_HOSTNAME` to the value of `socket.gethostname()`; rewrite `%APPDATA%\dev-team-agents\data\machine-id`
(UTF-8 **without BOM**) to point at the `machines\<id>` subtree that holds the projects; verify with
`devteam doctor` and `devteam list` in a new terminal; sign in again if the session lived elsewhere.
After the fix, `devteam machine adopt <id>` replaces the manual rewrite.

### Risks & Dependencies
- **Risk:** the looser match lets two cloned images with the same name share an id. ADR-0013 already
  accepts this; the new ADR records it and `doctor` keeps warning.
- **Risk:** stores already damaged stay on an empty subtree after upgrading. **Mitigation:** `adopt`,
  the `doctor` report and the CHANGELOG recovery note.
- **Assumption:** CPython's `gethostname()` on Windows returns the DNS host name.

### Definition of Done
- [ ] Simulated app env and terminal env on one Windows host resolve the same machine id, and
      `auth status` keeps the session
- [ ] No code path deletes a subtree; `adopt` only rewrites the pointer, under lock and atomically
- [ ] `--json` changes are additive only
- [ ] Lints and scoped tests pass; scoped review closed with its findings table
- [ ] ADR, wiki and CLI docs updated; README and README.pt-BR in sync
