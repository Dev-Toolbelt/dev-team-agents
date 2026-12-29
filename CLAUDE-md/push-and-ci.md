# Push and CI Monitoring

> Companion to [`CLAUDE.md`](../CLAUDE.md) § Push & CI Monitoring Rule. `CLAUDE.md` keeps the rule summary and the links here.

## Push & CI Monitoring Rule

Before any push or merge the user asks for — by command or in plain language — run the **Dirty-Tree Pre-flight** (`skills/shared/git-workflow/SKILL.md`): uncommitted changes go through the `/devteam:commit` flow automatically, then the push or merge runs.

When the user **explicitly asks to push** (a commit alone does not count) — including via `/devteam:push` — and the GitHub CLI is configured (`gh auth status` succeeds):

1. **Load `skills/shared/github-actions/SKILL.md`** and follow it.
2. If the repo has workflow files (`.github/workflows/*`, cached in `preferences.json` as `ci_cd_detected`), **ask the user first** with a dynamic quiz (`AskUserQuestion`): watch CI and auto-fix (recommended), push only, or other. Only proceed to watching if they opt in.
3. If watching, watch the triggered run and, on failure, run the capped **diagnose → fix → re-push** loop (max 3 attempts), reporting a **one-line summary** to the user each cycle.
4. Stop and hand back to the user when the run is green, the 3-attempt cap is reached, or the failure is not auto-fixable (missing secret, infra, required approval). Never disable/skip a workflow or weaken a test to force green.

If `gh` is not configured or there are no workflow files, push normally and skip both the quiz and the monitoring loop. The same quiz gates the push that happens when opening a PR via `/devteam:pr`.

## Local macOS Gate

`ci.yml` has no macOS job. `helpers/mac-gate.sh` runs on the maintainer's Mac what those jobs ran: the desktop app's install and unit tests, the full Python suite, and the provider contracts for every provider. Lint is not part of it. The decision is [ADR-0134](../docs/development/adrs/0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md). The macOS app is built, signed and notarised on the maintainer's Mac by `helpers/mac-release.sh`, and `release.yml` only collects it (ADR-0135). The procedure is in `packaging/README.md` § The macOS app, built on the maintainer's Mac.

### Install

```bash
bash helpers/mac-gate.sh install            # writes the pre-push hook
bash helpers/mac-gate.sh install --chain    # keeps an existing pre-push hook and runs it first
bash helpers/mac-gate.sh status             # hook, toolchain and the pass recorded for HEAD
bash helpers/mac-gate.sh uninstall          # removes the hook, restores a chained one
```

- One install covers every worktree of the clone. Without `--chain`, an existing hook makes it stop and change nothing.
- **Run `install` again after the gate scripts change.** The hook runs copies stored in the git directory, not the checkout's files. `status` says when a copy differs.
- The gate needs the Node version in `app/.nvmrc`. If it is missing, the gate stops and prints the `nvm install` command.
- `install` accepts `core.hooksPath` only when it is unset or points at this repository's own hooks folder.
- **After moving the repository**, run `status`. If it reports a stale `core.hooksPath`, unset it (`git config --unset core.hooksPath`), then run `install` again.
- On Linux and Windows `install` does nothing.

### What a push does

| Push | Effect |
|------|--------|
| `main` | Runs the gate on the pushed commit and refuses the push if it fails. A commit whose tree already passed goes at once |
| `vX.Y.Z` or `app-vX.Y.Z` tag | Refuses a commit that is not on the remote's `main`, runs the gate if there is no pass, then posts the commit status `macos-gate`. Needs `gh` signed in |
| Any other branch, or a deletion | Nothing |

Measured runs took 21 to 32 minutes (1256 s, 1572 s and 1938 s, 10 cores, other sessions active). Each run copies the repository's objects to a temporary folder, about 337 MB, and deletes it at the end. `PY_JOBS=<n>` changes how many Python modules run at once. A pass counts only for the Python, macOS and bash versions that produced it, so updating any of them means a new run.

The gate is not a sandbox: it runs the commit's code on your account. Each part gets an empty `HOME` and few environment variables, and its git cannot use SSH, but a direct `ssh` call still reads your real `~/.ssh`. Review outside contributions before running it on them.

To avoid waiting inside the push, run `bash helpers/mac-gate.sh run` on the commit first. An agent starts it in the background, because a foreground command stops at 10 minutes. `git push --no-verify` skips the hook; an agent never uses it.

### Release: gate, then `main`, then the tag

```bash
bash helpers/mac-gate.sh run <commit>   # 21 to 32 minutes; start it first, in its own terminal
git push origin main                    # returns at once after a recorded pass
git push origin vX.Y.Z
```

The pushes are separate commands. A single push with both is refused, because the commit is not on the remote's `main` when the hook runs. `release.yml` builds nothing unless the tagged commit has the `macos-gate` status. The desktop app is different: push `main`, run `helpers/mac-release.sh` for the commit, then push the `app-v` tag (`packaging/README.md` § The macOS app, built on the maintainer's Mac). `helpers/mac-release.sh` refuses while a Release run for the tag is queued or running.

### When something goes wrong

| Case | What to do |
|------|------------|
| The push fails with a closed connection after the gate passed | Push again. Git opened the connection before the gate ran, and the recorded pass lets the second push go at once |
| The hook says its own files are missing | It refuses the push. Run `bash helpers/mac-gate.sh install` again |
| The gate fails | Read the log path it prints, fix the cause and push again. The failed run removed any older pass for that tree |
| A tag reached GitHub without the status (hook not installed, `--no-verify`, or a tag created on GitHub) | `ci-passed` stops and nothing is built. With the hook installed, delete the remote tag (`git push origin :refs/tags/vX.Y.Z`, after the user confirms) and push the tag again |
| A pull request was merged in the GitHub interface | No hook ran, so `main` has no macOS result for that commit. Fetch `main` and run `bash helpers/mac-gate.sh run origin/main`. A release tag on that commit runs the gate anyway |
