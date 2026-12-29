---
name: repo-release-prep
description: Release runbook for the dev-team-agents repository itself, not for a bound project. Runs consistency checks, validates README sync, determines the correct version bump, and creates the git tag. Use before any version tag is created.
---

# Release Prep

This skill guides the release process for this repository. It orchestrates existing scripts and enforces the rules defined in `CLAUDE.md § Versioning`.

Source of truth for versioning rules: `CLAUDE.md § Versioning`.

---

## When to Use

Invoke this skill before creating any `vX.Y.Z` git tag. Do not tag directly — always run through this checklist first.

This also applies to an `app-vX.Y.Z` tag for the desktop app. Its Mac files must already be in the draft release
(`helpers/mac-release.sh`, see `packaging/README.md` § The macOS app, built on the maintainer's Mac). Do not
push an app tag before that. The skill does not run the Mac script.

---

## Step 0 — Present the Release Plan

Before running any checks, present a plan with:
- Proposed version bump (major / minor / patch) and rationale
- List of validation steps to execute
- Any known risks or items that may block the release

State explicitly: **"Awaiting your approval before proceeding."**

---

## Step 1 — Determine the Version Bump

Read the commits since the last tag:

```bash
git log $(git describe --tags --abbrev=0)..HEAD --oneline
```

Apply the rules from `CLAUDE.md § Versioning`:

| Change type | Bump |
|---|---|
| Agent behavior changes, removed skills, breaking install changes | **major** |
| New agents or new skills | **minor** |
| Fixes, clarifications, doc updates, script patches | **patch** |

If commits span multiple categories, apply the highest bump that applies.

Get the current version:

```bash
git describe --tags --abbrev=0
```

Calculate the next version and confirm with the user before proceeding.

---

## Step 2 — Orphan Skill Scan

```bash
bash helpers/orphan-skill-scan.sh
```

- **AUTO-FIXED** lines: verify the affected agent still reads correctly
- **ACTION REQUIRED** lines: resolve before continuing — do not tag with orphaned skills

---

## Step 3 — Agent Compliance Check

Run the linter — it enforces the frontmatter contract (`name`, `description`, `tier`, `model`), the skill identity rules, the quiz-first rule, and the tier↔model↔`tiers.json` drift guard:

```bash
bash helpers/agent-lint.sh
```

Then verify by hand what the linter does not cover:

- [ ] Has `## Foundational Rule` section
- [ ] Has `## Immutability Warning` section
- [ ] Coding agents have `## Worktree Isolation` section
- [ ] File is within the ceiling enforced by `helpers/size-limits.sh`

```bash
bash helpers/size-limits.sh
```

The agent ceiling is `AGENT_LIMIT` in that script; no run banner or `## Before You Finish` section is required. Anything approaching it should move reference material into a skill — do not raise the ceiling to make an agent fit.

---

## Step 4 — README Sync Check

The rule from `CLAUDE.md`: any change to `README.md` must be reflected in `README.pt-BR.md` in the same commit.

Check if they diverged since the last tag:

```bash
git diff $(git describe --tags --abbrev=0)..HEAD -- README.md README.pt-BR.md
```

If `README.md` changed but `README.pt-BR.md` did not (or vice versa), stop and sync them before continuing.

---

## Step 5 — Verify Package Exclusions

The install script strips `CLAUDE.md`, `scripts/install.sh`, and the entire `helpers/` directory from the tarball. Confirm exclusions are still in place:

```bash
grep -n "CLAUDE.md\|helpers\|install.sh" scripts/install.sh
```

Expected: at least one line per file referencing exclusion from the extracted content.

---

## Step 6 — Validate User-Invocable Skills Table

For each entry in the `§ User-Invocable Skills` table in `CLAUDE.md`, verify the skill file exists:

```bash
# Example for each row in the table:
ls skills/skill-creator/SKILL.md
ls .claude/skills/agent-creator/SKILL.md
```

If any file is missing, stop — do not tag until the table and the filesystem are in sync.

---

## Step 7 — Auto-Docs and Language Check

Review commits since the last tag for:

1. **Observable behavior changes** (new agent/skill, renamed file, changed install flow, new script flag) → `README.md` and `README.pt-BR.md` must be updated. If not, update before tagging.
2. **Language** → scan new/modified `.md` files for non-English content (except intentional exceptions). Flag any violations.

```bash
git diff $(git describe --tags --abbrev=0)..HEAD --name-only | grep "\.md$"
```

---

## Step 8 — Published App Supports the Store Shapes

```bash
python3 helpers/store-shape-gate.py
```

Needs `gh` signed in and the `app-v*` tags fetched. Exit 1 lists the store keys or numbers the last published desktop app does not declare: publish an app version that declares them before tagging, or that app goes read-only. Exit 2 means the comparison did not run; fix the cause, do not skip it. `release.yml` runs the same check, but only after the tag is already public.

---

## Step 9 — Create the Tag

After all checks pass:

```bash
# Stage and commit any last-minute fixes
git add -p   # review what's staged

# Push main first
git push origin main

# Create the annotated tag
git tag -a vX.Y.Z -m "Release vX.Y.Z"

# Push the tag, as a second command
git push origin vX.Y.Z
```

Run both pushes on the Mac where the pre-push hook is installed (`bash helpers/mac-gate.sh status`
says whether it is). Run `bash helpers/mac-gate.sh run <commit>` first, in its own terminal. The measured runs took 21 to 32
minutes. Then push `main`, which returns at once after a recorded pass. For the tag it also posts the
`macos-gate` status, which `release.yml` requires. Never use `--no-verify`. Setup and other cases:
`CLAUDE-md/push-and-ci.md` § Local macOS Gate.

Confirm the tag is visible:

```bash
git describe --tags
```

Tag a commit of `main`, the one its push ran CI on; tagging right after the merge is fine. The tag
runs no CI of its own: `release.yml` starts with `ci-passed`, which requires the `macos-gate` status,
then waits for that `main` run and
builds nothing unless it ends green, and refuses a commit `main` never ran CI for. Jobs that never
got a hosted runner are re-run by `ci-retry.yml` (up to attempt 4), and `ci-passed` keeps waiting
through those retries, so a release no longer needs a manual re-run for a runner shortage. A
failing test still stops it.

When `ci-passed` gives up instead — its 90 minutes ran out, or it reports that the retry of jobs that
never got a runner did not start within 10 minutes — re-run the failed jobs of that `main` run
(`gh run rerun <id> --failed`), then re-run the Release run: `ci-passed` checks again and nothing was
published.

If `ci-passed` stops because the `macos-gate` status is missing, the tag did not go through the hook.
Install the hook, delete the remote tag (§ Rollback Reference, with the user's confirmation) and push the
same tag again. Nothing was built.

---

## Step 10 — The Desktop App Release (`app-vX.Y.Z`)

CI does not build the macOS app. Its order differs from a framework tag:

1. Push `main`, as in Step 9.
2. Run `bash helpers/mac-release.sh <version> <commit>` on the Mac. It needs green CI and a gate pass
   for that commit. Run it with `--dry-run` first when the signing setup has changed.
3. Push the tag `app-v<version>` as a second command.

Setup, the failure table and the limits are in `packaging/README.md` § The macOS app, built on the
maintainer's Mac. Step 8 still applies: the published app must declare the store shapes this CLI writes.

## Rollback Reference

If a tag was pushed incorrectly:

```bash
# Delete local tag
git tag -d vX.Y.Z

# Delete remote tag (confirm with user before running)
git push origin :refs/tags/vX.Y.Z
```

Do not run the remote delete without explicit user confirmation.
