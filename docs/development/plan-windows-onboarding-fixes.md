# Plan — Windows onboarding: machine-record noise and workflow tool wording

**Status:** Approved — 2026-12-21, by the user. Runs in an isolated worktree cut from `main`.

Two independent fixes from a Windows user report (framework 2.58, app 0.13), approved on 2026-12-21.
Decisions: leftover record sets are not touched or archived; record the change as an ADR-0098 amendment;
the tool fix is wording only and loosens no rule.

## Plan — Quieter machine-record finding and remaining identity gaps

### Diagnosis
- 2.55.x recorded the host name differently from the app (`gethostname()`, since `COMPUTERNAME` is dropped) and from terminals/hooks (`%COMPUTERNAME%`); every switch minted a new machine id and a new subtree.
- Fixed in v2.56.0 (commit a5e699f2). Older sets have no `previous` history, so `doctor` labels only one of them.
- `check_machine()` in `doctor.py` warns for any other subtree, even an empty one, so it returns at every bind.
- Remaining gaps: `DEVTEAM_HOSTNAME` is dropped by `headless._ENV_NAMES`, `providers._ENV_PASSTHROUGH` and the app updater env; a failed host name lookup ("unknown") re-issues the id.
- Unconfirmed without the friend's data: that the unlabeled sets predate his 2.56 install.

### Steps
| # | Action | Files | Par. | Agent |
|---|---|---|---|---|
| 1 | Warn only when another set holds something recoverable; add `kind` and `recoverable_projects` to `subtrees[]`; unknown-host guard; pass `DEVTEAM_HOSTNAME` | `scripts/lib/devteam/{doctor,machine,paths,headless,providers}.py` | A | backend-developer |
| 2 | Pass `DEVTEAM_HOSTNAME` in the updater env | `app/src/main/trustedUpdateProcess.ts` | A | frontend-developer |
| 3 | Amend ADR-0098 | `docs/development/adrs/` | A | software-architect |
| 4 | Python tests, env passthrough over `ALL_PROVIDERS` | `tests/` | B | backend-test-specialist |
| 5 | App updater env test | `app/test/` | B | frontend-test-specialist |
| 6 | Wiki, README, README.pt-BR, CHANGELOG | docs | B | technical-writer |
| 7 | Scoped review | diff | C | reviewers |

Nothing is deleted or moved in the store.

### Data to collect on the friend's machine (PowerShell, no credential values)
```powershell
devteam version
devteam doctor --json > "$env:TEMP\doctor.json"
Get-Content "$env:APPDATA\dev-team-agents\data\machine-id"
Get-ChildItem "$env:APPDATA\dev-team-agents\data\machines" -Directory | Sort-Object CreationTime | Select-Object Name, CreationTime, LastWriteTime
Get-ChildItem "$env:LOCALAPPDATA\dev-team-agents\core" -Directory | Select-Object Name, CreationTime
hostname; $env:COMPUTERNAME; [System.Net.Dns]::GetHostName()
"proc=$env:DEVTEAM_HOSTNAME user=$([Environment]::GetEnvironmentVariable('DEVTEAM_HOSTNAME','User')) machine=$([Environment]::GetEnvironmentVariable('DEVTEAM_HOSTNAME','Machine')) mid=$env:DEVTEAM_MACHINE_ID home=$env:DEVTEAM_HOME"
Get-ChildItem "$env:APPDATA\dev-team-agents\data\machines\*\registry.json" | ForEach-Object { $_.Directory.Name; (Get-Content $_ -Raw | ConvertFrom-Json).projects.PSObject.Properties | ForEach-Object { "  " + $_.Name + " " + $_.Value.path } }
```

## Plan — Say why a tool cannot run a workflow on its own

### Diagnosis
Deliberate safety rule (ADR-0073 § 6), not a detection bug. Unattended runs need a bounded session.

| Provider | Native Windows | macOS / Linux | Reason code |
|---|---|---|---|
| Claude Code | blocked | runs | `sandbox-unavailable` (no sandbox on native Windows) |
| opencode | blocked | blocked | `no-bounded-shell` |
| Codex | runs after admin setup | runs | has its own Windows sandbox |

The defect is the wording: it reads as "broken or not installed", opencode gets a generic text, and the "no tool found" alert shows with tools installed.

### Changes (app only, `en` and `ptBR`; no rule loosened, no CLI output change)
- Tag: "installed · terminal only here" / "instalada · só no terminal aqui".
- Claude Code: installed and working; no sandbox on native Windows; choose Codex or run the command in a Claude Code terminal session.
- opencode: installed and working; running on its own it refuses the shell commands devteam needs, on any system.
- Alert: "none of the installed AI tools can run workflows on their own" when at least one is installed.

### Steps
| # | Agent | Files | Par. |
|---|---|---|---|
| 1 | frontend-developer | `app/src/shared/i18n/onboarding.ts`, `app/src/renderer/newProject/copy.ts`, `ProviderChoice.tsx` | A |
| 2 | frontend-test-specialist | `app/test/renderer/newProjectIntake.test.tsx`, `app/test/i18n/catalog.test.ts` (scoped run) | B |
| 3 | Scoped review (frontend-reviewer) | diff | C |

### Not included (each needs an ADR-0073 amendment and security sign-off)
Claude through WSL2; a Claude or opencode command allow-list without a sandbox.

### To verify on the user's machine (PowerShell)
```powershell
devteam detect --json --path "<project folder>"
claude --version
opencode --version
codex --version
codex sandbox setup --help
wsl -l -v
```
`--current-user` in the Codex setup command the app shows has not been confirmed against current Codex docs.
