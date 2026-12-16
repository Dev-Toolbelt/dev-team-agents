# Plan — Fix the Windows upgrade path (read-only app, broken installers, orphaned projects)

**Status:** Approved on 2026-12-16, ready for execution

> **Pre-flight decisions (2026-12-16).**
> 1. One PR for everything below. The CLI changes ship together as a minor release (v2.58.0, new command), followed by app 0.13.0. There is no v2.57.1.
> 2. App 0.12.0 is published from `origin/main` before this work starts, to take published apps out of read-only mode. It is not a step of this plan.
> 3. The release gate keeps ADR-0014 as it is: a store shape the client does not declare stays unsupported.
> 4. Releases, tags, pushes and the PR itself are done by the user after the run. The run makes local commits only.

## Problems and root causes

| Id | Symptom on Windows with CLI 2.57.0 and app 0.10.0 | Root cause |
|----|----|----|
| P1 | App is read-only, bind is refused with exit 4 | `540d007` added the `global_plugin_settings` store shape (`scripts/lib/devteam/compat.py:100`); no app declaring it was published. Nothing compares a CLI release with the last published app (`app/test/real-cli.test.ts` compares main with main) |
| P2 | A project is offered as `.dev-team-agents` | The folder picker accepts the harness folder (`app/src/main/ipc.ts:952`, name prefilled at `app/src/renderer/screens/Projects.tsx:839`), and `scripts/lib/devteam/project.py:93` `resolve_root` returns that folder as the root outside a git repo with no `project.json` above |
| P3 | App update check fails with 403 and offers no way out | Probably GitHub's anonymous rate limit. Independently: unsigned builds are published as pre-releases (`.github/workflows/release.yml:939`) and `app/src/main/appUpdater.ts:63` drops pre-releases for a stable installed version; the `error` state (`app/src/shared/about.ts:14`) carries no release link |
| P4 | `migrate` with opencode or codex exits 3, `ModuleNotFoundError: No module named 'devteam'` | Installers import `devteam` through `PYTHONPATH` (`scripts/install-opencode.sh:297`, `scripts/install-codex.sh:270,306`, `scripts/install.sh:1056`). The CLI's embedded Python has a `._pth` file, which makes Python ignore `PYTHONPATH`. Regression from `f585c6e` and `5eba28d`. Reproduced locally |
| P5 | Bound projects disappeared, dozens of machine ids in the store | Up to v2.55.2 the app and the terminal resolved different host names, so each alternation issued a new machine id (fixed in `a5e699f`). What is missing: `devteam machine adopt` points at one subtree only; there is no way to merge the others |

## Steps

| # | Action | Owner | Files / Areas | Tests | Par. |
|---|--------|-------|---------------|-------|------|
| 1 | Replace `PYTHONPATH=... python3` with the path passed as an argument and `sys.path.insert(0, ...)` in every shipped heredoc or `-c` that imports `devteam` (pattern: `scripts/hooks/session-start.sh:296`) | backend-developer | `scripts/install-opencode.sh`, `scripts/install-codex.sh`, `scripts/install.sh`, review `scripts/install-cli.sh:204` | New test running the installer path of every provider in `ALL_PROVIDERS` under a Python with a `._pth` file, with a provider map that fails on a provider without a case; static check that rejects `PYTHONPATH=` before `python3` in shipped scripts | A |
| 2 | `project.resolve_root` never returns a `.dev-team-agents` folder (or a path inside it) as the project root; `bind` and `migrate` get the same guard before any write | backend-developer | `scripts/lib/devteam/project.py` | Target `.dev-team-agents` outside git resolves to the parent | A |
| 3 | Windows CI smoke: after installing the CLI, `devteam bind` a temp project with claude, opencode and codex on the embedded Python | devops-specialist | `.github/workflows/windows-cli.yml` | The job itself (runs after push) | A |
| 4 | Wiki entry "the embedded Python ignores PYTHONPATH" plus a reuse-registry rule for script-to-Python imports | technical-writer | `docs/wiki/windows/`, `docs/wiki/README.md`, `docs/development/reuse-guidelines.md` | `helpers/canonical-facts.py` | B |
| 5 | App: choosing `.dev-team-agents` or anything inside it resolves to the parent folder, and the suggested name comes from that folder. Bump the app to 0.13.0 (`app/package.json` and lockfile) | frontend-developer | `app/src/main/ipc.ts`, `app/src/renderer/screens/Projects.tsx` | Scoped `app/test` | C |
| 6 | App updater: unsigned builds follow the pre-release track; every `error` state carries `releaseUrl`; 403/429 with `x-ratelimit-remaining: 0` says it is GitHub's rate limit | frontend-developer | `app/src/main/appUpdater.ts`, `app/src/shared/about.ts`, About renderer, i18n | `app/test/appUpdater.test.ts` | C |
| 7 | App read-only banner gets a "download the updated app" action that opens the releases page through the already allowed external-link path | frontend-developer | Compatibility banner renderer, i18n | Component test | C |
| 8 | `devteam machine merge <id> [--apply]`: dry run by default; copies into the current subtree the registry entries and `projects/<id>/` folders it does not have; never deletes, moves or overwrites (a conflict is reported); takes the store lock; additive `--json`; classified as mutating in `compat.py`; `doctor` suggests `adopt` or `merge` | backend-developer | `scripts/lib/devteam/machine.py`, `cli.py`, `compat.py`, `doctor.py` | Merge without conflict, conflict, dry run writes nothing, lock | C |
| 9 | Release gate: a `v*` release fails when `compat.store_schemas()` has a key or number the last published `app-v*` does not declare in `APP_STORE_SCHEMAS`. Add the check to `repo-release-prep` and `release.yml` | devops-specialist | `.github/workflows/release.yml`, `.claude/skills/repo-release-prep/SKILL.md`, `helpers/` | Script tests with fixtures | C |
| 10 | ADR: a CLI is released only when the published app already declares every store shape (complements ADR-0011 and ADR-0014) | software-architect | `docs/development/adrs/` via `new-adr.sh`, index | — | C |
| 11 | Docs: `machine merge`, troubleshooting for "my projects disappeared", CHANGELOG, README and README.pt-BR in sync | technical-writer | `CLAUDE-md/`, `README.md`, `README.pt-BR.md`, `CHANGELOG.md` | `helpers/canonical-facts.py`, `helpers/size-limits.sh` | D |
| 12 | Scoped review: `backend-reviewer`, `frontend-reviewer`, `security-specialist`, `software-architect`; apply in-scope findings; rerun the helpers and scoped tests | main session | Diff of the run branch | Scoped | — |

## Out of scope

- Signing the Windows app (ADR-0027, ADR-0055).
- Making the ADR-0014 write gate depend on whether data exists on disk.
- Any automatic write to a user's existing store: recovery is run by the user.

## Definition of Done

- [ ] The installers of all three providers import `devteam` under a Python with a `._pth` file
- [ ] Neither the CLI nor the app treats `.dev-team-agents` as a project root
- [ ] An unsigned app build sees pre-releases, and every update error shows the releases link
- [ ] `devteam machine merge` exists, previews by default and deletes nothing; `doctor` suggests it
- [ ] A CLI release ahead of the published app's store shapes is blocked, and the ADR is written
- [ ] Docs updated, helpers and scoped tests pass, scoped review done
