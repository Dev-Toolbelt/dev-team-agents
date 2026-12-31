# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Added
- **Download log.** A run's log, a check's log, or the log of a start that died before it named a run saves as one text file. It is offered from the run's Activity header, the Histórico row menu, a failed check, and such a start. Main builds the file: secret-shaped text is redacted, the home folder reads `~`, other user names read `<user>`, and dropped lines are stated. The file can still hold client data. Main keeps up to 5,000 lines and 1,000,000 characters per run while the app is open.
- **`devteam store access` restores the Codex sandbox's read access to devteam's folders on Windows.** Without a flag it only reports, and exits 1 when access is missing. `--repair` gives the local group `CodexSandboxUsers` read and execute on the store's `core` folder and on the two working folders a pre-run check and a tool run with no project use (`tool-clarify`, `tool-outputs`), plus read-attributes on the folders above them. It creates those two folders and this machine's folder when they are missing. It reports success only after the sandbox reads a file in `core` and one from inside a working folder. It grants nothing else in the data store, takes no path, removes no entry and is refused in an unattended run. Nothing runs it for you. The JSON result adds `tool_folders` (`state`, `paths`, `changed`, `problems`, `problem_count`); the top-level `changed` and `problems` cover `core` only (ADR-0137).
- **Repair access button in the desktop app.** It shows on the tool screen's pre-run check section and in the "run failed" alert when Codex's sandbox cannot read the harness. It asks for confirmation, lists the folders it cannot fix, then runs `devteam store access --repair`. It never runs on its own, has a 15-minute limit, and reports the outcome as a toast if you have left the screen.
- **Extra sandbox probe on Windows.** Before a Codex pre-run check or a run with no project, devteam also reads a file from inside the working folder. On a healthy machine this adds about 3.6 seconds to the first probe pair (measured on the maintainer's machine). The working-folder repair was tested on throwaway folders, not yet confirmed on the affected machine.
- **A visual reference library ships with every project as the `visual-reference-library` skill.** It holds 800 website references for 20 business segments; the notes are in pt-BR and link to Behance, Dribbble, Pinterest and motion-site pages. `ui-ux-designer` and `frontend-developer` use it for public sites that have no visual direction yet, or when a page needs a motion idea. It ranks below the client's own words, design system and facts. The 60 animation effects and their prompts ship in the skill's `efeitos/` folder; the effect tools, catalogue and demo page stay in the dev-only `helpers/efeitos/` (ADR-0138).
- **`/design-reference` (contributor-only).** Takes one or more design or frontend references (video, link, image, GitHub repository, PDF or folder) and decides which parts should change our skills and agents. It first checks `docs/wiki/external-sources/evaluated-repositories.md` for an earlier evaluation, and it can add entries or animation effects to the visual reference library. It shows a verdict table and asks once before any file is written. Stripped from the package with `.claude/`.
- **`choreograph` and `improve-animations` ship as third-party skills.** `choreograph` covers several elements moving together: sequence, overlap, interruption and timeline. `improve-animations` reviews, speeds up, finds and removes motion; its `interrupt` mode fixes how motion behaves when the user interrupts it. Both are pinned to the same upstream commit as `emil-design-eng`, `break-ui` and `mobile-native`.
- **A GSAP reference and a video/GIF reference for the frontend.** Both sit under `skills/architecture/frontend-patterns/references/`. A "Choosing an animation tool" section sends a task to the installed library first, then to CSS or native, then to Motion or GSAP. `frontend-developer` reads it; `ui-ux-designer` reads the video/GIF reference. No GSAP or video tool is installed.
- **The design system has an optional Motion entry.** It records durations, easing, reduced motion and the timeline. A project without motion is never reported as missing it.

### Changed
- **Questions come in rounds, specs are checked before approval, and discovery is sized to the request.** Facts are looked up and only decisions are asked, claims about current behavior are checked against the code, and `discovery-mode` now carries the superpowers MIT notice. Ideas from [mattpocock/skills](https://github.com/mattpocock/skills) (`558baad`, MIT), [tech-leads-club/agent-skills](https://github.com/tech-leads-club/agent-skills) `tlc-spec-driven` (`5f4930b`, CC-BY-4.0, Felipe Rodrigues; repository MIT) and [obra/superpowers](https://github.com/obra/superpowers) (`522986d`, MIT, Jesse Vincent).
- **Agents show proof that a change works, and QA uses the screen.** One `Proof:` line per criterion, a bug is reproduced before the fix, QA reports one result per scenario with screenshots (video when one image is not enough) and `not verified` when no browser opens, and QA findings go to the developer. Ideas from [pstack](https://github.com/backnotprop/pstack) (`dc8edf6`, MIT, Lauren Tan), [superpowers](https://github.com/obra/superpowers) (`522986d`, MIT), [tlc-spec-driven](https://github.com/tech-leads-club/agent-skills) (`5f4930b`, CC-BY-4.0) and [Codeminer42/skills](https://github.com/Codeminer42/skills) (`b12541d`, MIT).
- **Sprints end in something observable, tasks have a size rule, and coverage is checked in every layout.** Ideas from [mattpocock/skills](https://github.com/mattpocock/skills) (`558baad`, MIT), [tlc-spec-driven](https://github.com/tech-leads-club/agent-skills) (`5f4930b`, CC-BY-4.0) and [superpowers](https://github.com/obra/superpowers) (`522986d`, MIT).
- **A red test must fail for the right reason, and a review finding is checked before it is applied.** Ideas from [superpowers](https://github.com/obra/superpowers) (`522986d`, MIT).
- **One ADR threshold in every mirror:** hard to reverse or a real trade-off, with reasoning that is not obvious. Ideas from [mattpocock/skills](https://github.com/mattpocock/skills) (`558baad`, MIT) and [tlc-spec-driven](https://github.com/tech-leads-club/agent-skills) (`5f4930b`, CC-BY-4.0).
- **The smallest-complete-change ladder is corrected and stays switched off.** Correct behavior wins over fewer lines and the never-cut list is longer. Ideas from [ponytail](https://github.com/dietrichgebert/ponytail) (`c018488`, MIT).
- **A usage limit is a pause, and remaining usage is looked at before a long run.** Steps are not split into needless agents, and unmeasured savings claims are gone. Ideas from [alethe-orchestrate-skill](https://github.com/Kc1t/alethe-orchestrate-skill) (`bcc53a6`, MIT, Kauã Miguel).
- **Replies put what you must do near the top.** Step updates are shorter and nothing important is left for later. Ideas from [i-have-adhd](https://github.com/ayghri/i-have-adhd) (`658a9d0`, MIT, Ayoub Ghriss).
- **The look of a UI comes from the client's facts.** `frontend-design` is rewritten (still Apache-2.0, with a change notice), existing design is respected, `frontend-reviewer` checks identity with evidence, `/devteam:relayout` loads skills that exist, and setup no longer asks to install `frontend-design` or `web-design-guidelines`, which already ship. Ideas from [hallmark](https://github.com/nutlope/hallmark) (`04977e1`, MIT).
- **A sprint with two or more tasks gets one whole-sprint review, and review prompts stay neutral.**
- **`emil-design-eng` applies when building UI; motion review goes to `improve-animations`.**
- **`break-ui`, `mobile-native` and `emil-design-eng` move to one upstream commit.**
- **`tokens.css` requires three duration tokens.** `--duration-fast`, `--duration-base` and `--duration-slow` must be defined. `/devteam:design-system` now writes the three duration tokens. An existing `tokens.css` keeps working; the site prototype adds missing durations to its own copy.
- **Tools and runs open in tabs of their own (desktop app).** Each tool's form and each run has its tab, **Runs** always shows the list, and closing a form with something in it asks first. The run buttons **Restore** and **Open** now both read **Details**.
- **Picking a project for a tool.** The choice **In a project** is now **Dev Team Agents project**, and its list is searchable, alphabetical and shows names only.
- **Redaction covers more secret shapes.** The CLI redacts more forms of credentials in task text and activity lines, camelCase names such as `accessToken` or `dbPassword` included, and the app does the same in the Download log. This is best effort: it cannot find every secret, so do not rely on it for a secret you know.
- **A tool starts only on a ready destination.** Start, Check again, Run anyway, the automatic start after a clear check, and Resume each run the preflight first; a failing check refuses the start before anything is spawned. A run with no project does the same.
- **A failed check offers Check again, and Run without checking is removed.** This is a user decision. Run anyway stays at the round cap. The "Ran without checking" label stays for older and CLI runs.
- **A run that never started offers no Resume** and does not say that work was done.
- **The unbound-folder and no-git messages are localized.**
- **The run contract says a folder outside git is normal.** Only when no `.git` is in the folder or above it, the session skips the git steps (branch, diff, git-ignore check, commit) and does not run `git init`. A bound project still needs git.
- **A failed pre-run check shows the tool's own words.** When a check ends without a result, the form shows what the tool said under "What the tool said", redacted and cut to 1000 characters. The message above it still says why the check stopped.
- **The account check no longer applies to `devteam autopilot delegate` (with `--revoke`) and `children` (ADR-0135).** A parent run already passed it at `start`. `autopilot surfaces` and a forked child's own `start` are still checked, so once the check is enforced, an account that lapses overnight starts no new run. This release only warns.

### Deprecated
- **`review-animations` and `animation-performance` are deprecated.** Use `improve-animations` (`review` / `performance`) instead. Both are still shipped unchanged and are removed in 2.64.0. A user who invokes a deprecated skill directly by name sees no notice.

### Fixed
- **opencode agents and commands start again.** Six agents and the commands that run on them asked for a `low` effort that `opencode/hy4-flash-free` does not offer, and opencode 2.x refuses the turn. They now use `default`. Run `devteam update` to render them again.
- **The desktop app says access was denied instead of calling a file missing.** This covers workflow documents, listed output files, chosen input files, and a project's or tool run's folder. Nothing is opened in that case, and a document path outside the project gets the same answer as before.
- **Files written by a run with no project are readable again on Windows.** With the Python the installer ships, the run folder got an access list without the user's account, so what Codex's sandbox wrote there was denied to the user and the step ended "finished without writing". Run and check folders now inherit their parent's access list. A step whose result cannot be opened now says that access is denied, or another program is using it, and names the path. Folders made before this fix are not repaired, so resuming such a run can show that message; start a new run. A file briefly held by another program is tried again for up to 1.5 seconds.
- **A tool run or pre-run check with no project no longer fails because its folder is not a git repository.** With no `.git` in the folder or above it, the engine skips the git steps. A bound project still needs git and is refused with `reason: no-git`. Where a `.git` is present but git fails, a warning says ignore protection could not be verified, once per step; the step goes on.
- **`doc-path.sh` follows the project's docs layout when no Python runs.** It answered the `development` paths, which failed the logo kit of a `site` project. `scripts/lib/docs_root.awk` now reads the same `project.json` and layout map, and refuses an input above 65,536 bytes. When it cannot tell, the keys and the three flags (`--layout`, `--readonly`, `--writable`) print nothing and exit 3; `new-adr.sh` stops with a message.
- **`.devteam-tmp` removal retries on Windows for up to 3.5 seconds.** The warning names the first path left and why.
- **The app resumes a project workflow by its name.** Resume from the run list or the run detail works for a project workflow such as `static-site`, as it already did for a tool. An unknown name is still refused.
- **A run that a newer run replaced cannot be resumed.** The app refuses to resume it.
- **Harness read check on Windows.** Before a Codex session, devteam checks that the sandbox can read the bound devteam core. When it cannot, the workflow step stops before the model session, names the folder, and says to run `devteam store access --repair`, then to start the run again or resume; a step in a project can also use `devteam bind --mode copy`. A pre-run check stops and names the same command and its folder; it does not offer starting the run without the check. Failures the repair can address carry `"repair": "store-access"`. Copy mode applies only to runs in a bound project. Before, the session started, and the failure appeared later with no reason (ADR-0137).
- **The sandbox check no longer ends Codex's helper early.** The check's processes stay open until the session ends, because Codex's background helper may still be granting read access.
- **A command stops instead of guessing when it cannot read a file it needs.** A skill, reference or script the command must read that cannot be read ends the run with the reason and no result marker. The session no longer writes a path or format from memory.
- **Resume after an update.** A run interrupted before `devteam bind` or `devteam sync` can resume after it, when the bind changed only the files it manages. A run whose protected files changed some other way, or already differed from its baseline before the bind, still refuses to resume, and so does one whose shared configuration something else edited while the bind ran. A bind of another worktree leaves the run as it was. A project folder that was moved keeps its run. A run killed moments before the bind no longer blocks it: a run lock left by a dead process of this computer is taken at once. A warning about a kept baseline names the workflow and run.
  - **A resume is also refused when the change comes from a setting the run could write.** A plugin turned on or off in `.dev-team-agents/plugin-settings/` during the run, an `orchestrator_default` from a `user-data/preferences.json` written during it, or a provider that a bind with no `--provider` added from a new folder, is not accepted. Neither is a plugin that was enabled before the run but never synced into the project's files. A release that gives a plugin its first MCP server or instruction block also refuses the resume, by design: start a new run.
  - **Upgrade the CLI before you update the core.** `devteam update` syncs with the CLI that runs it, and it does not upgrade the CLI. With a CLI of 2.62.0 or older, the sync leaves unfinished runs refused. Upgrade the CLI first (`brew upgrade devteam`, `install-cli.sh` again, or the Windows installer), then run `devteam update`. If you run the CLI from a clone, `git pull` it first. To download the core with the old CLI, use `devteam update --no-sync`, upgrade the CLI, then run `devteam sync --all`.
- **`devteam bind` without `--mode` on a copy project returns it to links, with a warning.**
- **The app's Resume refuses a run that has already finished** instead of starting a new one.
- **`devteam bind` works again on a project already in copy mode.** A second bind, in copy or link mode, was refused as a v2 vendored install and pointed to `devteam migrate`. Old `agents/`, `commands/` and `CLAUDE-md/` folders beside a copy bind are still refused.
- **`devteam autopilot start --command <name>` is read as `autopilot start`.** The option overwrote the parsed command name, so the account message said `devteam  is blocked` and a client that declared older store schemas was refused. The flag is unchanged.

### JSON contract

**Contract version: `1` → `1` (unchanged).** Additive only:

- Kept `activity`, `substep` and `finding` events carry `at` (epoch seconds).
- The `activity` line of a failed shell command carries `exit_code`. Only the number is taken from the tool's output.
- The run record gains `environment` (`devteam_cli`, `devteam_core`, `os`, `provider_version`), written at every start and resume. It holds no path or user setting.
- A failed preflight check carries an optional `reason`: `unbound`, `provider-unbound` or `no-git`.

## [2.62.0] - 2026-12-29

### Added
- **Grants for forked sprints on Autopilot (ADR-0135), disabled on every surface.** `devteam autopilot surfaces` lists where it is enabled, `delegate` issues a one-use, 10-minute grant for one run branch, `delegate --revoke <delegation-id>` ends one child or revokes one unused grant, and `children` reports each child (with `--wait`). The `merge`, `push` and `draft-pr` verbs refuse a branch whose head moved after its child ended. The sprint command's route for an enabled surface is written, but no surface is enabled, so requests still ask or run attended as before.

### Changed
- **Desktop app 0.15.1.** The first version whose macOS app is built on the maintainer's Mac (ADR-0136). Its settings screen describes the new `sprint_execution_strategy` default, which needs CLI 2.62.0.
- **An agent can no longer arm Autopilot in another session (ADR-0089, amended).** The guard refuses a session tool call or a `claude`, `codex` or `opencode` launch whose prompt would arm Autopilot, on every provider. Add `--attended` to that prompt, or type the command yourself. PowerShell launches such as `Start-Process claude` are refused too. A prompt read from a file or a variable set by an earlier command is not seen.
- **Several sprints fork by default (ADR-0130, amended).** `sprint_execution_strategy` defaults to `native-forks`. A request that selects two or more sprints runs one fork per sprint; a single sprint still runs in the session unless `--orchestrate` asks for a fork. The new default applies to every project with no stored value, including projects bound before this release, once they sync to it. A stored `worktree` is kept, with the previous `--all` behavior; a v2 preferences file usually holds one, because the installer and the session-start backfill wrote every default into it. To keep the previous behavior where nothing is stored: `devteam prefs set sprint_execution_strategy worktree --scope project --path <project root>`, or without `--scope` and `--path` for every project that stores no value of its own; each other project picks a global value up at its next `devteam sync`. Where a project stores `worktree` and you want forks, run the `--scope project` command with `native-forks`: a global value does not override it. Until forks can run on Autopilot, each such request asks once: forks with you present, the sprints in this session on Autopilot, or stop.
- **Desktop app 0.15.0.** It ships the canvas, board and git cleanup changes and the Windows run fixes listed under 2.61.0.
- **The macOS desktop app is built on the maintainer's Mac and CI only collects it.** `helpers/mac-release.sh` builds, signs and notarises the dmg and zip, then uploads them to a draft release. `app-collect-mac` replaces the `macos-latest` build job, which was removed. The release does not read `MAC_CSC_*` or `APPLE_*` secrets any more. The app is signed and notarised as before, and app users get the same signed app. Framework and CLI users see no change (ADR-0136).
- **App releases are published with `--latest=false`.** GitHub's "Latest" release stays a framework `vX.Y.Z` (ADR-0136, open question 2).
- **`helpers/mac-release.sh` checks more before it builds and uploads.** It refuses while a Release run for the tag is queued or running,
  accepts only team `3YUPW966XU`, checks team, bundle id and version on the dmg and the zip app, re-checks the draft before each upload,
  and refuses an unexpected draft asset. `app-publish` refuses a draft file with no digest.
- **Documentation.** `app/README.md` links to `packaging/README.md` for the app release procedure. The procedure covers the version bump, the pre-push hook,
  the Publish-button rule, leftover drafts, the two re-run buttons and a replacement Mac.
- **The Windows app job needs `CLI_UPDATE_PUBLIC_KEY` on every release**, signed or not, because its key check always runs.
- **Known open question.** A signed older build with a higher version in the feed passes the signature check. `ElectronSquirrelPreventDowngrades`
  is not set (ADR-0136, "The change of trust").

### Fixed
- **A signed desktop app is offered app releases published as GitHub pre-releases (ADR-0087 amendment).** Until both platforms are signed, app releases carry that flag so that the latest GitHub release stays the CLI (ADR-0028), and a signed, stable build ignored every one of them. A release whose tag has no suffix is now offered when it carries this platform's updater metadata. An up-to-date Mac reports that it is current. **Macs on 0.14.0 or earlier need one manual download of 0.15.0, because the old filter is inside the installed app.**

## [2.61.0] - 2026-12-28

### Added
- **Local environment catalog (ADR-0126).** `/devteam:up` and `/devteam:down` record how the project starts and stops, per mode (Docker or local), in the `environment` key of `.dev-team-agents/project.json`, after a discovery. `/devteam:up` records only after a healthy start. The file changes and is not committed. Later runs read the catalog and skip discovery until a source it read changes. `/devteam:up refresh` reads the docs again.
- **Remembered local start and stop (ADR-0127).** Answering `Run and remember on this machine` (or `Stop and remember on this machine`) stores an approval for the exact commands shown. The approval binds each command, its folder and the parts of the files it reads, so a change asks again. Start and stop are approved apart. Setup steps, risky commands, data removal and a `make` command that reaches Docker Compose always ask. `/devteam:up forget` drops this checkout's approvals.
- **Five more risk flags on the `devteam docker up` preview:** `provider`, `use_api_socket`, `secret_outside_checkout`, `config_outside_checkout` and `env_file_outside_checkout`. None can be remembered. A compose stop asks again after any change to the compose configuration.
- **`devteam environment show`, `record`, `request` and `forget`.** `show` reports the catalog state, the commands it would run and every reason to ask. `record` writes the catalog from a file. `request` writes the pending question for one plan. `forget` removes remembered approvals. Only the approval hook stores an approval, from the user's own answer.
- **An orchestrated sprint request runs each sprint in a fork of the session.** The request works on every provider; the fork needs a surface that can create one. `--orchestrate` with a scope and `--all`, or with chosen sprints, makes the session the orchestrator. Each sprint runs in a fork titled `Sprint <n>: <sprint name>`. The parent creates the worktrees, answers questions and merges only with your yes; forks commit only locally. After a confirmed merge it archives that fork session, unless it shares a worktree with another session; the conversation is kept. Claude Desktop, the Claude CLI and opencode have been observed forking, titling and answering a fork. Codex Desktop is proven only for creating a fork, and the Codex CLI cannot run a sprint in a fork because its sandbox blocks the commit. When a fork cannot be made, the session asks how to continue. With `sprint_execution_strategy=native-forks`, `/devteam:sprint <scope> --all` uses session forks on every provider that can create them; the default `worktree` is unchanged. Unattended runs stay Codex-only and capability-gated. See [sprint-orchestration](skills/shared/sprint-orchestration/SKILL.md).
- **`session_title` on each node of `devteam backlog graph --json`.** It holds the fork title, so every provider uses the same string. The field is additive; existing fields are unchanged.
- **The always-loaded routing block is version 9.** A sprint orchestration request goes to `/devteam:sprint` instead of sub-agents. Installed projects report a stale routing section until `devteam update` and the health check refresh it.
- **The app's canvas can clear idle and ended sessions.** A button in the outline leaves only the sessions with something running. A cleared session returns when it has new activity, and the hide finished toggle shows them all. Nothing is deleted.
- **Finished work closes in one format (ADR-0128).** The last message of an activity opens with a title marked ✅, ⚠️ or ❌, then a short summary, then only the sections it needs: Where it is, Delivered, Verification, Risks, Out of scope, Needs you, Next step. A small task gets a title and one to three lines. A per-prompt line keeps the format in long sessions on Claude Code, Codex and opencode. The rule is in `skills/shared/output-format/references/closing-message.md`. It reaches bound projects after `devteam update`.
- **`/devteam:teardown` (ADR-0125).** Removes what finished work left behind: merged branches without a question, then worktrees, Docker stacks and processes after one confirmation, with volumes as a separate question (kept by default). An unattended or autopilot run only lists. `/devteam:merge` and `/devteam:sprint` name it at the end and do not run it.
- **`devteam process list` and `devteam process stop` (ADR-0125).** Lists local processes by working directory and sends SIGTERM to the chosen ones, never SIGKILL. `process stop` carries an ask rule on every provider. Processes are not checked on Windows.
- **`devteam temp list` and `devteam temp clean --apply` (ADR-0125).** `/devteam:teardown` also cleans the temporary folders Claude Code sessions leave behind: ended sessions' folders are removed, the current one is emptied, both only after confirmation and with their size shown. `temp clean --apply` carries an ask rule on every provider. Codex and opencode keep no such record and are reported as not checked.
- **`devteam docker status --volumes` and `devteam docker down --volumes --expect <digest>`.** Removes the previewed volumes of an isolated worktree stack.
- **`devteam docker down --if-idle`.** Refuses (`stack_not_idle`) a stack with a container in use.

### Changed
- **Most hooks run faster on Windows.** They start fewer processes. Median times on one idle Windows machine: session start 4.2 s to 2.9 s, each prompt 5.4 s to 1.9 s, before a shell call 3.4 s to 1.9 s and before an edit 3.2 s to 2.3 s, after a shell call 1.2 s to 0.6 s and after an edit 3.2 s to 1.7 s. The Stop hook gained nothing from this one; see the next entry. A loaded machine can take several times longer.
- **The Stop hook's ADR and reuse checks run faster.** They start far fewer processes, which matters most on Windows, where the antivirus scans each one. On one Windows machine, single runs on this repository went from 77 s to 4.6 s for the ADR check (40 touched paths, 126 ADRs) and from 25 s to 1.8 s for the reuse lint. Messages and exit codes are unchanged, except for the file names listed under Fixed. The contributor-only `agent-lint.sh` went from 118 s to 2.9 s and `orphan-template-scan.sh` from 15 s to 0.7 s.
- **Local start and stop follow one skill.** `/devteam:up`, `/devteam:down`, the Visual Check Gate and sub-agents read `skills/devops/local-environment/SKILL.md`.
- **A sub-agent may start a plain Docker Compose stack, but never stop one.** It starts only when the catalog check, the preview and the stack's flags pass, and it reports back otherwise.
- **`devteam docker up --apply` runs once per compose project at a time.** A second start while one runs exits 4 with `up_in_progress`, and nothing starts.
- **The routing block is version 10.** A plain-language request to start or stop the project runs `/devteam:up` or `/devteam:down` and spawns no agent. The version 8 and version 9 changes stand.
- **`devteam environment record` carries an ask rule on every provider,** in the form of `devteam docker map --apply`. An older CLI does not know `devteam environment`. With one, `/devteam:up` and `/devteam:down` work as before: they always ask and remember nothing.
- **The opencode plugin needs opencode 1.18.29 or later, or 2.3.0 or later.** Older 1.x versions are not supported. One plugin file serves both lines (ADR-0129). The version table is in `docs/providers.md`.
- **An idle session counts as ended after 3 hours unseen, instead of 6.** It applies to the task board and the canvas on every provider. A session that is working, or has a task or agent still running, keeps 6 hours, and so does the worktree guard of `devteam git cleanup` and `devteam process list`. `--ended-after` still applies to every session, and `tasks list --json` gains `idle_ended_after`. By default `ended_after` no longer covers idle sessions with nothing running: read `status`.
- **The worktree summary box is replaced.** Work in a worktree now shows a "Where it is" line in the closing message: worktree path, branch, base, commits, push state and Docker stack.
- **The app's canvas outline is collapsed from its own title row.** The toolbar's Outline button is gone. Collapsed, the outline leaves a narrow rail that reopens it.
- **The outline can be resized** from its left edge, with the pointer or the keyboard. Its width and collapsed state are remembered across restarts.
- **Canvas full screen opens with the outline collapsed.** It can be reopened there, and leaving full screen brings back its previous state.
- **Board and Canvas head with the section name** ("Board", "Board > Canvas") instead of the project name.
- **The sidebar toggle sits on the top row**, the logo is larger with space below it, and the notification bell has more room from the window edge.
- **Autopilot offers its next steps as questions (ADR-0089).** A running run says in plain words to write any message, which pauses it and shows the options. Pause and end ask the question with options you can choose, instead of telling you to type a `/devteam:autopilot` command. The typed commands still work.
- **A run the `Stop` hook ends gets one closing turn.** When a run ends on time, at its hard maximum or stalled, the agent writes the report and asks the next-step question once. Child sprints of an orchestration do not ask.
- **A plain-language request for autonomous work asks instead of suggesting a command.** The always-loaded routing block is version 8; `/devteam:health-check` offers the update to existing projects.
- **`resume` refusals and the pause hint name no command.** They ask for the `Autopilot — resume it` option.
- **`/devteam:sprint status` is easier to read.** Each scope gets one heading and one table, ordered by sprint number, with status icons (🚀 marks a ready sprint), one period column, and a legend with totals in the title. The output also lists what each open sprint depends on and which sprints can run in parallel, and puts the suggested command in its own code block. The text follows the project's `language` preference (Portuguese, Spanish, else English); messages about graph errors stay in English.
- **`devteam backlog status --json` is unchanged.** Its fields and order stay the same. The dependency data is in the text output only; `devteam backlog graph --json` has the raw graph.
- **Update the CLI and the installed core together.** On Codex the command passes `--provider`, which an older CLI rejects.
- **`devteam git cleanup` (also the desktop app's cleanup).** A pull request merged at the same SHA needs no idle wait; ancestry alone still waits 7 days. Protected and long-lived branches are never offered, and a worktree in use by a run, agent session or editor is skipped. The preview adds the `use` and `after_stack` fields, `worktrees[].head` and new skip reasons, among them `unsafe_name` for a branch or path that is unsafe in a shell line.
- **Contributor CI runs faster (ADR-0133).** The Python legs start once the lint, security, packaging, edge-function, database and slim-bootstrap gates pass, not after the desktop-app job. Each leg runs in three shards. The Python 3.9 floor moves to `ubuntu-24.04`. No shipped behavior changes.
- **The macOS checks run on the maintainer's Mac instead of in CI (ADR-0134).** `helpers/mac-gate.sh` and its pre-push hook run the desktop app tests, the Python suite and the provider contracts before a push to `main` or a release tag. `ci.yml` asks for no macOS runner, its provider contracts run in one Linux job, and the Homebrew formula check of a release runs on Linux. A release builds only when its commit has the `macos-gate` status. The macOS app is still built in CI. No shipped behavior changes.

### Fixed
- **The reuse lint no longer misses files with unusual names.** An untracked root-level `a=b.ts` ended the scan of later files, a name starting with `-` cut the report short, a tracked name starting with `:` was skipped, and `src/x[y].ts` was reported for lines of `src/xy.ts`.
- **Hooks read the right edited file on Windows.** The ADR notice could name files that only another session had edited, and the branch-overlap warning could not match an edited file. Wrong records left behind expire on their own about a week after their session ends.
- **An edit is recorded against the right tree.** On every OS, an edit by full path in a session started in a subfolder, and an edit inside a worktree nested in the checkout, were recorded as another file.
- **A `git.exe` or `bash.exe` planted in a cloned project on Windows (ADR-0026 amendment).** Windows searched the project folder before PATH, so a planted program could run or hide the real one. The CLI and the hook scripts now set `NoDefaultCurrentDirectoryInExePath` for their own processes. The Git Bash lookup, `devteam git`, the Codex compaction hook and the opencode plugin skip the current folder and the project, and keep searching after a rejected hit. The project includes every repository around it, also for unattended sessions, and is recognised with quotes in a PATH entry or spelled with `\\?\`, `\\localhost\d$` or a trailing dot. Commands the user owns (`devteam cred local exec`, `docker`, the QA sign-in, sprint merges, provider CLIs) do not receive the setting. `devteam cred local exec` itself no longer finds a bare command that exists only in the current folder; write it with a path, such as `.\name`. The ADR lists what is not covered. Not yet checked on a real Windows host.
- **Shell guards read PowerShell.** The autopilot guard reads each command as PowerShell on every provider, and the full-suite, credential, staged-secret and modern-web guards recognise the `PowerShell` tool. Ask rules exist for `PowerShell(...)` as well as `Bash(...)`. Short aliases such as `gc`, `type` and `sls` sent through `Bash` still pass the credential guard. This is best effort, not a security boundary (ADR-0132).
- **The commit secret guard sees a commit whose `-C` or `-c` value has spaces and is single-quoted or partly quoted.** `git -C 'my repo' commit` and `git -c user.name="a b" commit` were not recognised as commits, so nothing was scanned. A backslash-escaped space (`my\ repo`) is still not recognised.
- **The credential guard no longer warns about a POSIX name that only starts like the store.** A backslash is part of a filename there, so `data\secrets` is not the store's `data` folder.
- **Codex and opencode hooks and guards on Windows run under an absolute Git Bash (ADR-0026).** A bare `bash` can be WSL's launcher or nothing, so hooks and guards could be silently off. Windows projects already bound for Codex must run `devteam sync` to pick up the change. The opencode plugin never takes a Git Bash from the current folder, a relative PATH entry or the project (its repository included), and keeps searching after a rejected hit. Without one it spawns nothing and blocks nothing, logs a warning, on 1.x also writes it to stderr and shows a toast, and on 1.x and 2.x has the agent tell you once. The opencode side is not yet checked on a real Windows host.
- **Git cleanup no longer leaves a worktree folder half-deleted.** On Windows it probes the folder with a rename first. It reports `in_use`, `restore_failed`, `partially_removed` or `use_unknown` instead of failing silently (ADR-0125 Amendment).
- **Docker bind sources under the checkout are no longer flagged as a risk,** so an approval for them can be remembered. A drive root is flagged as `host_root_mount`.
- **Sprint titles with accented characters work on Windows.** The shipped Python one-liners read and write UTF-8. The fork title snippet also finds Python through `scripts/lib/python.sh`, strips a carriage return and stops before the fork when it gets no title; that snippet is not yet checked on a real Windows host.
- **`compose exec` works in Git Bash.** `MSYS_NO_PATHCONV=1` is documented for it.
- **The credential guard no longer hangs on a drive-style working directory.** With `PWD` as `C:/...` in Git Bash and no `.dev-team-agents/state-dir` above it, a command that reached the pointer search (one naming a credential or secret, or a forced `git add`) left the hook spinning at full CPU until its timeout. opencode then refused the command; Claude Code and Codex let it through unchecked. The search now stops at the drive root.
- **The credential guard now refuses a Windows credential store read in the common Git Bash spellings.** Only the spelling the store was configured with was matched, and never `C:\...`. It now recognises `C:\...`, `C:/...`, `/c/...`, `~`, `$HOME`, `$APPDATA` (with or without quotes closing before the slash) and the `state-dir` pointer that `devteam bind` writes, on every provider. PowerShell forms such as `$env:APPDATA` and WSL `/mnt/c` paths are not covered. Linux and macOS verdicts are unchanged.
- **Exporting a tool's files is much faster.** The secret scan now runs once over all the files of an export or a step commit, instead of once per file. A scan that fails, or whose findings cannot be matched to a file, keeps every file back, and nothing is written to the destination before the scan answers. A scan that could not complete is reported as that, not as a finding, and an export's scan is given 120 seconds.
- **Files left by a killed export are removed on a later run.** An export deletes its own `.devteam-export-*` temporary files in the destination folder once they are a day old, and exports and step commits do the same for private scan copies.
- **Unattended sessions on Windows find Git Bash.** Programs that look `bash` up on `PATH` now find Git Bash rather than the WSL launcher; a direct `CreateProcess` call with a bare name may not. `PATH` is left as it is when its first `bash` is already a real one, when there is no Git Bash, or when its folder would shadow another git, node or python.
- **The CLI ends quietly when the reader of its output goes away.** It exits 1 with no traceback, including the `OSError 22` Windows reports for a closed pipe.
- **The opencode refusal is in plain words** and says to choose Codex, or Claude Code on macOS or Linux.
- **The desktop app no longer stops a slow export after 20 seconds.** Exports have a five-minute limit and a clear message when they exceed it.
- **The desktop app shows messages about a run as a whole**, such as the tool being prepared, and says why a run failed before its first step.
- **`npm run dev:app` works on Windows.**
- **Isolated worktree stacks no longer publish the main stack's host ports.** The generated override used `ports: []`, which Compose merges with the base list, so every port stayed published. It now uses `!override` (Docker Compose 2.24.4 or newer; older versions start no isolated stack), covers profile-gated services and takes the project's mapped compose files. A check before starting refuses fixed or external volumes and networks, host networking and fixed container names, every command requires a non-empty project name, and it refuses writable mounts from outside the worktree and any mounted socket. Teardown keeps volumes unless the user says to remove them, and falls back to plain Compose when containers remain. The project name now matches `devteam docker` for non-ASCII folder names.
- **The opencode plugin runs on opencode 2.x.** The plugin file exports one default object that both opencode 1.x and 2.x load. Before this change no devteam hook ran on 2.x, guards included. A successful turn on 2.0 to 2.2 still runs no Stop, which needs 2.3.0 or later (ADR-0129).
- **A click in the canvas no longer leaves a thick focus ring** when a key is pressed afterwards. Keyboard navigation draws a thin one.
- **Running rows spin in the canvas outline**, and each outline icon has a tooltip.
- **"Show on board" in canvas full screen no longer leaves the app stuck.** Full screen now ends whenever the canvas is no longer shown.
- **The sprint status handles hostile or malformed sprint data.** A backslash can no longer turn sprint text into a live link or tag, and a sprint number longer than 9 digits no longer crashes the command: that sprint is still listed (its name can show as `[redacted]`) and is never suggested.
- **Replies keep the project's language in a linked git worktree.** The reminder sent with each prompt was missing when the worktree's `.dev-team-agents/` held only `project.json`. It now reads the main checkout's preferences whenever the worktree has none, on Claude Code, Codex and opencode.
- **Messages that send the agent to a skill name its installed path,** `.dev-team-agents/skills/...`, like every other shipped text. It applies to the autopilot hint, refusals and closing texts, the insights suggestion on unneeded agents, and the `hint` of the `worktree_not_started` refusal of `devteam docker up`.
- **Backlog and git cleanup tests no longer depend on what Windows cannot do.** Names Windows cannot create are checked directly against the safety functions on every OS. CLI text is compared with CRLF normalized, and worktree paths are compared by their real spelling. No assertion was removed. Test-only change; no shipped behavior changes.

### JSON contract

**Contract version: `1` → `1` (unchanged).** Two exit codes are corrected, both defects (ADR-0014 § 2). Any command whose stdout reader closed early now exits `1` instead of `120` or a traceback: the old outcome was the interpreter failing to write or flush a closed pipe. A change may already have been applied when this happens. `devteam workflow export` whose secret scan could not complete now exits `3` instead of `2`, or instead of `0` with the unscanned files counted in `skipped`: it used to answer that there were no files to export, that the file did not pass the checks, or that the rest had been exported, which was wrong. No keys changed.

## [2.60.1] - 2026-12-25

### Fixed
- **The Windows CLI installers of 2.60.0 were never built.** The repository tracked the `.opencode/skills/dev-team-agents` link, and the installer build refuses a committed tree that holds links. The link is no longer tracked. 2.60.0 has no GitHub release; 2.60.1 carries its content.

## [2.60.0] - 2026-12-25

### Added
- **`scripts/tree-state.sh`.** Prints one git tree hash of the working tree content (tracked changes and untracked non-ignored files), or `unavailable`, without touching the index, HEAD or the working tree.
- **`site` docs layout for static-site projects (ADR-0122).** A new static-site project records `"docs_layout": "site"`. Brand material goes in `brand/`, the layout proposals and prototype in `design/`, and the logo kit in `brand/logo-kit/`. Existing projects keep their folders; nothing moves.
- **`site` is not recorded over existing design files (ADR-0122).** A project with no commits that already holds documents or folders where `site` would look elsewhere keeps its layout, and the configure step says why.

### Changed
- **Checks run once per track, at the last writer (`scoped-test-execution` § Checks Handoff).** The last agent to write runs scoped tests plus the project's lint and type check once, when its work is finished, and reports a `Checks` table keyed to `scripts/tree-state.sh` (ADR-0123). Reviewers, QA and security read that table instead of rerunning the same checks. A row is stale only when a changed path falls in its coverage. The full suite still needs an explicit user request.
- **`prd`, `trd`, `design-flows` and `design-map` now have a path in the `development` and `site` layouts (ADR-0045).** They resolve to `product/prd.md`, `development/trd.md`, `design/flows/` and `design/screen-map.md`. Nothing new is generated or moved; the opt-in gated migration now moves an existing PRD or TRD. `/devteam:layout` and `/devteam:seo-guide` now read an existing `docs/product/prd.md`.
- **The static-site workflow commits every document it writes.** The briefing, SEO guide, content map, design system and implementation plan are committed in every repository, public ones included, with no review stop. A briefing in a public repository becomes public; the client's original files stay git-ignored. Sprints start from committed history.
- **Every machine on a `site` project must update.** The CLI and the installed core update together. A CLI older than this release rejects the `site` layout.
- **Commit size limits.** The new commit blocks take at most 1, 1, 1, 2 and 300 files, in the order briefing, SEO guide, content map, design system and implementation plan.
- **The implementation plan commits only what its step wrote.** Files under the specs and backlog folders that the step did not create or change (written or edited by hand, for example) stay uncommitted, are named in the step message and do not count toward the 300.
- **The desktop app's Library tab lists the specs and backlog folders.**

### Fixed
- **`scripts/tree-state.sh` printed `unavailable` on Windows Git Bash.** The object store path written to the temporary `alternates` file is now converted with `cygpath -m`, so native `git.exe` can read it. macOS and Linux are unchanged.

- **A workflow step that ends without its result says what the tool answered.** "The step finished without writing docs/product/briefing.md." now ends with an excerpt of the tool's final answer, also when the session ends without a result marker or fails. The excerpt is one line of at most 1000 characters, with secrets redacted, and it is kept in the run record. It is not shown when the answer is the provider's own error text, when the step is stopped or runs out of time, or after a sign-in failure. It applies to Claude Code, opencode and Codex (ADR-0073, amendment of 2026-12-23).
- **Commands that watch stdin no longer hand its pipe to child processes.** Reported on Windows 11: `devteam workflow run static-site` stayed at "Project setup" while `git rev-parse --show-toplevel` hung with no CPU. `workflow run`, `workflow clarify`, `tasks watch` and `notifications watch` now read stdin from a private descriptor and leave the null device in its place, for Claude Code, opencode and Codex alike. The hang was not reproduced locally.
- **A `git` that does not answer no longer hangs the project root lookup.** git's stdin is closed, and after 10 seconds the command fails with exit code 3 and a hint instead of waiting.

### JSON contract
- **`--json` artifact paths.** In `--json` output, the `specs` and `overview` artifact paths lose their trailing slash.

---

## [2.59.0] - 2026-12-21

### Changed
- **CLI installers activate a newer bundled framework (ADR-0121).** The Windows installer and `scripts/install-cli.sh` make the framework they bring the active one when it is newer than the active version, then run `devteam sync --all`. Silent installs (winget, `/S`) do the same. The desktop app's updater installs the CLI only (`--cli-only`, `/CLIONLY` on Windows) and keeps updating the framework itself. An installer never downgrades: a newer or pre-release active version stays active, and the installer prints the `devteam store use` command. A failed sync does not fail the install; it names the retry command. `devteam store install --activate-if-newer` applies the same rule, and its `--json` output gains `installed_now` and `activated`.
- **`devteam version` prints the CLI version.** A `cli:` line shows the CLI's own version. When the bundled framework is installed but not active, a hint names the `devteam store use` command.

### Fixed

- **`devteam doctor` warns about another machine record set only when this machine can recover something from it.** A set warns when it holds a recoverable project, or a session while this machine has none; an unreadable registry does not switch off the session rule. Other sets, including empty ones, are counted on the OK line. `subtrees[]` gains `kind` and `recoverable_projects` (additive, ADR-0014). Nothing is deleted or moved. ADR-0098, amendment of 2026-12-21.
- **`DEVTEAM_HOSTNAME` reaches headless workflow runs, the installers and the app updater.** Without it, those callers judged the machine id by another host name and could re-issue it.
- **An unknown host name keeps the machine id.** When the OS host lookup fails, a recorded id is kept with its `previous` history instead of being re-issued.
- **`devteam sync --all` and `devteam update` print each failing project's remedy.** A project whose refusal carries a hint, such as a v2 copy of a skill folder that asks for `devteam migrate`, now prints its error and hint. In `--json`, each `problems` entry gains `hint`, which is `null` when the refusal has none.

### Desktop app 0.13.1

- **The updater passes `DEVTEAM_HOSTNAME` to the CLI.** An update judges the machine id by the same host name as a terminal does.
- **The tool choice says why a tool cannot run workflows on its own.** An installed tool that cannot run workflows unattended is tagged "installed · terminal only here". Claude Code is named as lacking a sandbox on native Windows; opencode is named as unable to run them on any system. The "no tool found" alert becomes "none of the installed AI tools can run workflows on their own" when a tool is installed. No rule is loosened.
- **The Windows CLI update installs the CLI only (`/CLIONLY`).** The desktop app runs the CLI installer with the switch, so the framework, sync and tools stay with the update coordinator.

---

## [2.58.0] - 2026-12-17

### Added
- **`devteam machine merge <id> [--apply]`.** Copies the projects another machine record set holds and this machine lacks: its registry entries and `projects/<id>/` folders. A dry run is the default. Merge never deletes, moves or overwrites; a conflicting record is reported and skipped. `doctor` suggests `adopt` or `merge` for an extra record set. Recovery steps are in the README troubleshooting section.
- **Store-shape release gate (ADR-0118).** A CLI version ships only after the published desktop app declares every store shape the CLI writes. `helpers/store-shape-gate.py` runs in `release.yml`, and `repo-release-prep` checks it before a tag.

- **Tools ask their questions before the run (ADR-0120).** Before a tool runs, the app asks the questions the tool has, numbered, and checks again with the answers up to three rounds. `devteam workflow clarify <tool>` runs the check from the CLI, and `workflow run --answers-file` runs the tool with the answers. The check is read-only and writes nothing in a project; "Run without checking" is always offered.
- **Screen map and a per-task design slice for gated projects (ADR-0117).** A screen map template and the `design-map` doc key (`design/screen-map.md`). The flow template gains a prototype pin, a Screen ID, a Component column and `@<breakpoint>` PNG naming. Frontend tasks list their screens in a `**Screens**:` field. doc-flow gains § Canonical Version and § Design Consumption. `devteam design slice TASK-NNN [--json]` prints one task's screens, states, pinned prototype links, PNG paths, open design gaps and components. spec-lint gains design checks.

### Changed
- `devteam unbind --project-id <id>` removes a project by id. A path that is, or sits inside, a `.dev-team-agents` folder is refused for unbind.
- **CI runs the Python suite on Windows and macOS only (ADR-0119).** The Python 3.9 floor runs on macOS, because Windows skips the symlink and exec-bit tests the floor exists for. The provider contracts run as the last step of macOS Python shard 1 at 3.x, over every provider. The Linux Python legs and the Linux provider-contract job are removed; the Ubuntu gate jobs are unchanged. Linux stays a supported install, but CI no longer runs its Python tests or provider contracts, so a Linux-only defect is not caught by CI. If a branch-protection ruleset names `Python 3.x (ubuntu-latest, …)` or `Provider contract (…)`, a maintainer must update it.
- Existing gated projects see new `[NOT-READY]` and WARN lines (`[DESIGN-DRIFT]` among them) for frontend tasks until each flow carries a `prototype:` pin and tasks list `**Screens**:`. These lines never change the lint exit code. See `skills/shared/doc-flow/references/migration.md`, "Adopting pins in a project already on `gated`".

### Fixed
- **Installers import `devteam` on the embedded Python.** The Windows CLI ignores `PYTHONPATH` (its `._pth` file overrides it). The installers for Claude Code, opencode and Codex now pass the library path as an argument, so `migrate` no longer exits 3 with `No module named 'devteam'`. The Windows CI job binds a project with every provider on the embedded Python.
- **A `.dev-team-agents` folder never becomes a project root.** `bind`, `migrate` and the root resolution resolve it to its parent. The bind is refused when that parent is the home folder or a filesystem root.
- **Packaged CLI includes the missing modules.** The `design_flows` and `recall` modules ship with the CLI in the Homebrew formula, the Windows CLI build and `install-cli.sh`.
- **`spec_lint` runs on the embedded Python.** It imports its sibling modules, so it no longer fails with `ModuleNotFoundError`.
- **The legacy compact-rule migration no longer deletes your text.** A compact rule that differs from
  what a release shipped is now left as it is: text you added around it, edits inside it, or a quoted
  copy of its heading lower in the file are kept. Only a block that reads exactly as a release wrote it
  is replaced by the current rule. A project whose legacy block was edited keeps the old pre-compact
  rule until the current text from `templates/instruction-blocks/pre-compact-auto-summary.md` is merged
  by hand; bind and the installers now say so (`kept-legacy`).

### Desktop app 0.13.0

- **A picked `.dev-team-agents` folder resolves to its project.** Choosing that folder, or one inside it, in the project picker binds the parent folder, and the suggested name comes from it.
- **Update errors link to the releases page.** Every update error carries a link to the releases page. A GitHub rate-limit response shows its own message instead of a bare 403.
- **Unsigned builds follow the pre-release track.** An unsigned build is offered newer pre-release versions, so it no longer hides them.
- **Read-only banner links to the updated app.** The compatibility banner offers a download link when the app is read-only.

---

## [2.57.0] - 2026-12-15

### Added

- **`devteam doctor` warns about an enabled plugin whose required tool is missing.** The warning names
  the plugin and the missing binary and points to the install command or to disabling the plugin. It is
  one extra finding in the existing `findings` list, the same for every bound provider; no new JSON key.
- **A "Copy path" button on the desktop app's plugin PATH notice.** When a plugin's tools folder still
  has to be added to `PATH`, the notice names the folder and the button copies its full path. If the
  clipboard is refused, the path is shown so it can be copied by hand.
- **`devteam memory` writes and searches the session summary.** `add` takes JSON on stdin (or flags),
  `search` ranks past entries and the optional read-only archive, `show --latest`, `transcript <id>`
  returns a bounded, redacted slice of the session that wrote an entry, and `status` reports health.
  Each has `--json`. `doctor` gains a `memory` key. No new preference keys.
- **Session start points at the last session on this branch.** One `[DEVTEAM:HINT]` line names the
  last session's next step and its `devteam memory show` command. It is not queued after a compaction.
- **Plain-language replies and reports.** Replies and sub-agent reports lead with the answer, use common
  words and one idea per sentence, and drop restated requests, step narration and closing recaps.
  Identifiers and mandatory formats stay exact. The routing block in each provider's instruction file moves
  from `devteam:routing` v6 to v7.
- **Smallest-complete-change rule, off by default.** A skill sets the order for a change: every caller, test
  and fixture first, then reuse, the standard library, an installed dependency, a one-line expression and the
  least new code. A project turns it on per provider by adding one line to its own `CLAUDE.md` or `AGENTS.md`.
  No devteam command writes that line.

### Changed

- **Session summary rotation runs on every write and no longer depends on the agent.** Incomplete
  compaction stubs sit outside the entry cap, and the newest stub per branch is kept. Agents no
  longer trim the file by hand.
- **Recall re-delivers a pointer after a compaction, skips a repeat of the same one, and names an
  overflow.** Matching now uses paths, basenames, backticked identifiers and ADR numbers, not only
  keywords. When more entries match than fit, the last line says how many were left out and the
  grep to run.
- **The model sees a shorter skill listing.** Only the allowlisted skills appear in the model-visible listing.
  Every other framework skill still loads by path. The change lowers the initial context. A benchmark did not
  establish a statistically significant cost reduction, so this release claims no savings. On opencode the
  listing behavior is not yet confirmed at runtime.
- **Agents and commands no longer print a run banner.** Lint and a test over every provider render reject the
  banner. A sub-agent that ends with an empty final message is held once; reviewer and QA agents still need
  the review-result marker.

### Fixed

- **devteam no longer rewrites the line endings of `CLAUDE.md` or `AGENTS.md`.** Adding the
  pre-compact checkpoint rule to a file with CRLF line endings turned the whole file into LF. The
  writers of these files now leave the bytes outside their own block as they are (mixed line endings,
  a UTF-8 BOM) and write the block in the file's line ending: the rule blocks, plugin instruction
  blocks and their removal, the installers and the health check's fixes. A file without a final
  newline gets one when a block is added, and keeps it if the block is later removed. A file that
  was already converted is not converted back.
- **A `CLAUDE.md` or `AGENTS.md` that is not valid UTF-8 no longer aborts `devteam bind` or
  `devteam sync`.** The file is left byte for byte as it is and reported by name, and the other files
  and steps continue. `plugin enable`/`disable` and `unbind` report it the same way, and so does
  `doctor` when a plugin with an instruction block is enabled. The installers do not append to or
  rewrite such a file.
- **Skill paths resolve in bound projects.** Agents and commands name skills as
  `.dev-team-agents/skills/<category>/<name>/SKILL.md`. A link or copy bind now provides that tree. A project
  bound before this change needs one `devteam sync` to get it. `devteam doctor` reports any skill path that
  still does not resolve.
- **Claude Code can read linked skills.** A `link` bind adds `core/versions` to Claude Code's read access, with
  an `Edit` deny rule on the same directory. The deny rule is not a sandbox: an allowed interpreter command can
  still write there. `devteam unbind` removes what the bind added.
- **The run-records guard catches more spellings of a record path.** A path that names the run records
  is refused before any project lookup runs, so a lookup that fails cannot let it through. A record
  directory spelled with another letter case, with the long s (`ſ`), with an `st` ligature or with an
  invisible character that HFS+ ignores is recognized, also by the hook's prefilter when no run is
  active. A relative path is checked against the project root as well as the tool's working directory.

---

## [2.56.0] - 2026-12-15

### Added

- **Global plugin catalog.** A top-level Plugins tab next to Integrations manages RTK and
  Context Mode installation, configuration and enablement across bound projects. CodeGraph
  remains project-scoped. Plugin dialogs retain accessible installation progress, verification,
  success and failure feedback. App version: `0.12.0`.

- **Integrated App, CLI, and core updates.** The desktop app now offers one coordinated, measurable
  update flow with explicit machine-local consent, managed Homebrew/macOS `~/.local`/Windows x64
  channels, signed Ed25519 CLI manifests, and automatic restart after the safe handoff. Custom CLI
  paths and unsigned, development, or missing-key builds fail closed. The App version is `0.11.0`;
  a real production signed-release run remains a release prerequisite.

- **Saving a GitHub repository integration prepares the project's local Git state.** Selecting an existing GitHub repository in the desktop app initializes Git for a project that has none, points `origin` at the selection and, when the remote has commits, fetches every branch and checks out its default branch with upstream tracking. Local files that do not overlap the remote stay untouched, a path that exists on both sides with different content is refused, and nothing is committed or pushed.

- **Local Git preparation before binding a GitHub repository.** `devteam integration prepare` sets up the local Git state a GitHub project needs before its binding is saved. It needs only read access to the existing repository. It never creates a GitHub repository, commits, pushes, rebases, or replaces an existing `origin`, and a retry is safe. See ADR-0102.

- **Auto Pilot readiness settings.** Settings has an Auto Pilot section with a switch that keeps the computer awake on macOS and Windows while the app is open, leaving display sleep available. The request is released when the switch is turned off or the app exits. Tabs for Codex, Claude Code and OpenCode give provider-specific setup guidance with copyable commands, in English and Portuguese. A closed lid, forced hibernation, restart or a critical battery level are not prevented.

- **Structured checkpoints on compaction.** Each interactive compaction records a six-field session checkpoint (`Objective`, `Stopped at`, `Files involved`, `What changed`, `Failures and why`, `Next step`). The next context load uses the newest complete checkpoint from the current branch. An invalid block is recorded as incomplete. See ADR-0099. Every provider.

- **Ordered model priority with availability fallback.** A model tier can list several models in priority order. The first available model is used, and resolution falls back to the next one when a model is unavailable. Resolution fails open when availability cannot be determined. See ADR-0105. Every provider.

- **Plugin requirements install from pinned tools.** `devteam plugin install <name> --requirement <binary>` installs a plugin's declared requirement from the pinned tool set. The desktop app offers installation and retry for missing plugin tools. See ADR-0106.

### Fixed

- **Installing a plugin's tool configures a plugin that is already enabled.** After a `git pull`
  brought in an enabled plugin with no `devteam sync`, `devteam plugin install` left Claude Code,
  opencode and Codex without its MCP server and instruction block. It now writes them in every bound
  provider, and lists a file it cannot write in `problems` instead of failing, including one that is
  not UTF-8, which the desktop app now shows in the plugin dialog. A failed tool install gives a
  readable reason instead of a Python error, and the desktop app offers to run the same install again
  instead of reporting it as finished.

- **The branded development bundle starts the app when launched with no path.** On macOS, starting `Dev Team Agents.app` from `node_modules` by the Dock, Finder, `open`, a relaunch or a notification click showed Electron's "To run a local app" window, because the bundle had no app to run. Branding now installs a small entry into the bundle that runs this checkout's app exactly like `electron .` (same profile and single-instance lock), and says to run `npm start` when `dist/` is not built. `electron .` and `npm start` are unchanged. Development only; packaged builds are not affected. Claude, OpenCode and Codex are unaffected (desktop app only).

- **Plugin details stay within the dialog width.** The padding-free details layout no longer
  inherits negative body margins, and long paths and reference links wrap. Local development
  instructions clarify that plugin availability follows the installed core, independently of
  the app build and CLI checkout. App version: `0.11.1`.

- **A screenshot of another site no longer counts as the approved layout preview.** The Layout Preview Gate was skipped when the user gave inspiration images of other products as the target structure. Only a visual made for this screen of this project (an approved layout direction, prototype, design-tool export or earlier preview) skips it; other products' images now feed the preview. `/devteam:relayout` now asks the gate after its plan is approved, so the user sees the references translated into the project's design system before any code (ADR-0096 amendment). Every provider.

- **A plugin tool installed outside PATH shows a warning.** The plugin dialog reported a plugin as ready even when its managed bin directory was not on `PATH`, so CodeGraph's MCP server could fail inside the agent session. The dialog now shows the same PATH notice as the Tools screen.

- **CodeGraph indexes on Windows from any working directory.** The Windows `codegraph.cmd` launcher is resolved for indexing. The launcher receives a relative path to the project root, so a project path containing `&` or `^` is no longer read by `cmd.exe`. A test proves the index is built in the project root whatever directory the script is launched from.

### Changed

- **The tag name check moved into `release.yml`.** The `Tag name convention` job is now the first job of `release.yml` (`tag-name`, read-only, and `ci-passed` needs it) and `tag-name.yml` is deleted. The trigger stays `v*.*.*` / `app-v*.*.*`, so a tag outside that glob is no longer checked by anything, while a malformed name inside it (`v.1.4.0`) still fails `tag-name` and nothing builds.

- **Contributor authoring standards are no longer loaded on every task.** `## Authoring Standards` moved from `CLAUDE.md` to `CLAUDE-md/authoring-standards.md`; the always-loaded file drops from 81,271 to 41,425 bytes (672 to 497 lines) while the two User-Invocable tables stay inline for `helpers/orphan-skill-scan.sh`. The existing CLAUDE.md line ratchet is now warn 520 / fail 560, and `AGENTS.md` describes the two reading layers and no longer claims 62 KB. See ADR-0104. Every provider.

---

## [2.55.2] - 2026-12-10

### Changed
- **The desktop app job runs typecheck, lint, the electron-builder schema and the build on Linux only.** `05-app.sh` reads `APP_CHECKS` (`full` by default, `tests-only` on the Windows and macOS legs of `ci.yml`); those legs keep preflight, the node pin, the script contract, `npm ci` and the non-vacuous unit tests, and the log names each skipped phase.
- **The Python CI legs run as four module shards each.** `.github/scripts/ci/python_shards.py` splits the unittest suite by module (stdlib only, every module in exactly one shard), records per-module seconds as an artifact, and a `python-gate` label job sits behind the shards (skipped, not red, when one fails; never a required check). Until `python-timings.json` is refreshed from those artifacts with `python_shards.py merge`, shards split by module count; the time gain comes after that first refresh, and artifacts expire after 14 days, so refresh from a recent run. Job names now read `Python 3.x (windows-latest, shard 1/4)`. See ADR-0097.

### Fixed
- **On Windows a store lock that is being released no longer fails the writer waiting for it.** Creating the lock directory while another process deletes it returns access denied there, and `Lock.acquire()` raised at once. It now waits and retries until its timeout, and a denial that lasts the whole timeout names the real cause (`cannot create lock …`). Elsewhere a permission error still fails at once.
- **On Windows a workflow step no longer waits for a grandchild that holds its output pipe.** The tool started running before it was placed in its Job Object, so a grandchild it started in that window was outside the job and outlived it, and closing the pipe then waited for that grandchild to exit. The tool is now created suspended, placed in the job, then resumed (a tool that cannot be resumed is ended, never left suspended), and a pipe whose reader is still blocked is left for the reader to release.
- **An autopilot run no longer stalls on a waiting stop that is delivered twice.** A project with two Stop entries (this repository has both the contributor launcher and the vendored wrapper) runs the dispatcher twice per Stop. The first call used up the `devteam autopilot wait` signal and the second counted a no-progress stop and continued, so three waiting turns ended the run as `stalled`. A Stop whose fingerprint (session, transcript path, final assistant text, stored only as a hash) matches the stop just allowed as waiting, within 30 seconds and with no newer `wait` signal, is now allowed once more without being counted; a third delivery is judged normally. The run record gains one additive counter, `last_waiting_fp`.
- **A subagent finishing no longer pauses an autopilot run.** In the desktop app the subagent's final report reaches the main session as a prompt opening with `Another Claude session sent a message:` followed by `<agent-message from=…>`, and the run took it for the user coming back and paused. The task board no longer counts that shape as a user turn either. It joins the closed list of injected prompts (`tasks._INJECTED_PROMPTS`) that both read.
- **The autopilot guard judges the brace and glob targets of a recursive delete the way the shell expands them.** `rm -rf {<outside>/x,b}`, `rm -rf lin*/x` (through a link out of the worktree) and `find lin*/x -delete` passed because the guard read the unexpanded text. It now expands comma braces (up to 64 results, no sequences, no brace word over 4096 characters), refuses a target that still holds a brace or starts with `=`, and allows a glob only in the last path component, never one that can match `.`, `..` or an existing `.git`, so `rm -rf *` and `rm -rf .*` at the worktree root are refused while `rm -rf build/*` still passes. `find` options before the start paths no longer hide them, the program after `-exec`, `-execdir`, `-ok` or `-okdir` must be `rm` and its operands are judged like `rm` targets, and a `find` that deletes from a directory holding `.git` needs a name filter (and in a main checkout the `-name .git -prune -o` idiom). The `.git` check ignores case and follows links, every word after `--` is an `rm` operand, and on Windows a `~<digit>` short name is refused. Details in ADR-0089 section 20.
- **The autopilot guard splits a command into shell words in linear time.** It used the standard `shlex`, which grows each word by string concatenation, so an 800,000-character word took about 5 seconds. The new splitter returns the same words and raises the same errors as `shlex`, so no command changes verdict. Other patterns in the guard can still be slow on crafted input; the time limit below bounds them.
- **Long commands no longer slow the guards as much on macOS.** On the system bash 3.2 (`/bin/bash`), the full-suite, credential, staged-secret and autopilot guards were slow on long commands. An ordinary command of 130,000 characters now takes each shell guard a few seconds at most, with the same verdicts. The credential guard can still take over 30 seconds, and over two minutes at 1 MB, on a command made of many different `git add -f` or credential-file segments.
- **The opencode guard refuses a call its checks did not finish on.** A PreToolUse check still running at 20 seconds is ended and the call is refused with a message asking for long content to go in a file. On Windows, a process that Git Bash started can keep running after the hook ends. A hook that is missing or broken still lets the call through.
- **Older gaps in the autopilot guard are closed.** A JSON value that is itself the text `command` no longer hides the real command. The guards read the payload as UTF-8 on Windows and survive invalid bytes. A refusal with characters the terminal cannot print is still delivered. A payload nested too deeply is refused rather than passed. Paths that made Python raise an error no longer break the guard.
- **The autopilot guard refuses a call it cannot check within 5 seconds.** The refusal asks the agent to put long content in a file. Before an autopilot run is found, a guard failure still lets the call through, as before.
- **A refusal can no longer be delayed or lost while later checks run.** The PreToolUse hooks stop at the first refusal.
- **A provider CLI installed with npm starts on Windows.** An npm install leaves no `.exe`, only a `.cmd` and a `.ps1`, and a bare program name does not find a `.cmd`, so the desktop app showed "does not start" for tools that work in the terminal. One resolver (`provider_binary.resolve`) now serves the probe, `doctor`, the sign-in check and the workflow run. It reads npm's `.cmd` without running it and launches the program behind it. `devteam detect --json` reports `reason` and `headless` (with `headless_why`) for each installed provider; the fields are additive.
- **Native Windows is refused for unattended workflows where it cannot be safe.** Claude Code has no sandbox on native Windows, so `workflow run` refuses it in preflight. The desktop app disables a tool that cannot run workflows, says why, and preselects one that can, and opencode is disabled there too.
- **Codex workflows on native Windows use the elevated sandbox.** Without a configured Windows sandbox, Codex turns a workspace-write session read-only. The run passes `windows.sandbox="elevated"` and `features.prefer_mxc=false` on Windows and checks the sandbox once per process with one sandboxed no-op, run from an empty temporary folder, before the first Codex step. If that check fails the step stops with fixed setup steps and the exit code. It never falls back to the unelevated sandbox or to no sandbox. Preflight only notes that the sandbox needs a one-time administrator setup (the check can take 150 seconds, longer than the app waits). **Not verified:** Codex workflows on native Windows have not been run on a live Windows machine.
- **Security: a provider CLI planted in the project folder is never run, on every platform.** Preflight, the sign-in check, `devteam detect --path`, `doctor` and the run now skip empty and relative PATH entries, the current folder and any entry or hit inside the project, comparing the path and its real path (junctions, symlinks, 8.3 names, `\\?\`, mapped drives, a trailing dot). On macOS and Linux a `claude` or `codex` in `node_modules/.bin`, or found through a relative or empty PATH entry, used to run outside the sandbox. The tool also gets a PATH without the project's own entries, so a `node` planted there is not found by `#!/usr/bin/env node`; entries and hits are compared by path and by file identity (letter case, Unicode form, `/System/Volumes/Data`). **Consequence:** a provider CLI installed only inside the project is no longer used (install it outside, for example globally), and inside an unattended session the project's own `.bin` folder is not on PATH, so call project programs with `npx`, `npm run` or a path. A project that contains the home folder is not used as a filter. Not covered: the desktop app's first-task launcher on Windows still calls the tool by name from the project folder, and a standalone run skips the exact folder it was started from, not that folder's whole tree.
- **The provider probe and the sign-in check can no longer hang on a slow tool.** They are bounded for the whole process tree, including a child that keeps the output pipe open, and on macOS and Linux a short answer is kept while a child that holds the pipe is ended.
- **opencode installed by npm resolves on Windows in both layouts**, a native `.exe` or an extensionless node script.

### JSON contract

**Contract version: `1` → `1` (unchanged).** `devteam detect --json` adds five keys to each `providers.installed[]` entry: `reason` (`null`, `unsupported-launcher`, `not-started`, `timeout` or `failed`), `headless` (boolean) and `headless_why` (`null`, `does-not-start`, `sandbox-unavailable`, `no-bounded-shell` or `unsupported`), and two more, `headless_note` (`null` or `sandbox-setup`) and `headless_note_command` (`null` or the command a person runs once), set only when `headless` is true and the platform needs that setup (today Codex on Windows); they do not say whether the setup was done. The `workflow preflight` `provider` check may carry a note in its message. Existing fields and commands are unchanged.

---

## [2.55.1] - 2026-12-07

### Fixed
- **The desktop app's Tools and New project no longer fail with "The list of tools could not be loaded" on an installed CLI (v2.55.0).** The Windows installer, the Homebrew formula and `scripts/install-cli.sh` did not carry the files the workflow definitions read (the routing template, the two rule block templates and the agent roster), so `devteam workflow list` exited 2. Each package now ships them under `scripts/core` beside `scripts/lib`, and the CLI reads that directory first and the framework tree otherwise. The Windows installer smoke test and the formula's `test do` block now run `workflow list`.
- **One broken workflow definition no longer hides the others.** `devteam workflow list` lists every valid definition of the requested kind and reports the ones it could not load in a new, additive `problems` array (`{name, message}`, present only when there is one) and as a warning on stderr. The command then exits 1 with `ok: false` and the full payload, like every command that reports `problems`; the desktop app reads that as findings and still gets the list. A definition that is not UTF-8 or has a field of the wrong type is reported the same way instead of crashing the command. Preflight, run and status of the broken workflow itself still fail as before.

---

## [2.55.0] - 2026-12-06

### Added
- **Layout Preview Gate: a layout-shaped task is offered a visual preview before implementation (ADR-0096).** `/devteam:frontend`, `fullstack`, `mobile`, `design`, `plan` (at close, per approved spec), `architect` (after plan approval, before the Execution Strategy Gate) and `fix` ask the gate through `AskUserQuestion`. The preview surface is chosen by runtime capability: the `Artifact` tool first, then an image tool, then a local self-contained HTML file opened in a local browser, and otherwise the normal flow. Drafts stay in the git-ignored `.devteam-tmp/layout-preview/`. An approved preview is stored under the new `layout-previews` doc-layout key (`docs/design/previews/`, development layout only). The gate is never asked in the gated layout, on unattended runs or under autopilot. `/devteam:sprint` never asks; it forwards the stored preview. A screenshot of the current screen does not count as a visual reference that skips the gate. A preview is built from the affected screen's current code plus a local capture of the already-running app, kept in the git-ignored scratch folder, never published or committed, and deleted when the gate ends; attached screenshots or code alone are used when no capture is possible. It shows only the modified screen with no annotations on the page (notes go in the chat), and it is navigable for the requested interactions with CSS only, still without scripts. When no running local app can be captured the gate asks (`Open the app for me`, `I opened it — capture now`, `Continue without capture`); the first starts the app per the local-environment skill, as the one start the gate allows. `/devteam:seo` and `/devteam:design` (only when it spawns an implementer) are consumers too. The rule lives in `skills/shared/interaction-patterns/SKILL.md` § Layout Preview Gate and ADR-0096.
- **Desktop app 0.10.0 adds a run center: runs continue in the background and keep a history.** A tool run or a Static site run can be minimized and keeps running, and several runs can go at once, including two of the same tool. The status bar's **Runs** segment (`Cmd/Ctrl+J`) opens a panel with the live runs. A run for a busy project joins that project's queue and starts when the project is free; the queue is dropped on quit. The new top-level **Runs** screen lists the runs in progress and a persistent history, including runs started from the CLI (marked "via CLI"). A run has a label (default "<Tool> · <file>", suffixed " (2)" for duplicates), a detail screen, and a project **Library** tab that appears only when the project has outputs. The CLI gains `devteam workflow history`, `devteam workflow outputs`, `status --run`, `artifact --run`, `--label` on `workflow run`, and a `features` list. The machine-local `run-history.jsonl` and `workflow-runs/` records are new (ADR-0094). Changes to the `--json` output are additive.
- **Desktop app: a Tools menu runs the Logo Kit, the SEO guide and the Design system on their own.** The Tools button beside New project opens each tool's intake. A tool takes a destination: a new folder on this machine (the default, with no project to bind), whose results are saved as a `.zip`, to a folder of the user's choice, or revealed; or a bound project, whose files are written but not committed. The CLI gains `workflow list --kind tool`, `--standalone` on `workflow preflight` and `workflow run`, `--workflow` on `workflow status`, `artifact` and `export`, and `workflow export --written` (ADR-0092). The machine-local `tool-runs/` record and the `tool-outputs/` run folders are new. Changes to the `--json` output are additive.
- **Desktop app 0.9.0 makes the project Metrics history and rankings easier to read.** A fifth KPI shows the first recorded activity and elapsed calendar time. The vertical usage chart fills its row, opens on the current UTC month and accepts an inclusive UTC date range without changing the full-history KPIs. Coverage moves below the chart into grouped cards. Top 5 activity labels contain only the agent name. The agent table contains the 10 catalog-recognized Dev Team Agents with the highest token totals; provider and model tables use the same token-descending order.
- **Desktop app: the sign-in and Account screens are redesigned.** Sign-in is a split screen: a graphite brand panel with the Dev Team Agents lockup over three slow waves (still under reduced motion), and the form with the Google and GitHub marks side by side, an error alert above the form and a one-field code input drawn as eight boxes. The blocked screen and the password-reset step follow the same design. The Account screen has an identity header (initials, licence, days left in a trial, "Verified online", how the account was created, Sign out), a side navigation and groups of label, value and action rows; a row becomes a form only while it is edited, one at a time, and a draft is not discarded without asking. Deleting the account sits in its own danger zone with a three-step indicator. The Google and GitHub marks come from `ProviderIcon.tsx` (`AuthProviderMark`). No change to the CLI or its `--json` output.
- **Desktop app: nothing of the app shows before the account is signed in and entitled.** The app now holds this in every `gate_mode`: signed out, trial ended, banned, no valid licence or a check that could not run all show only the full-window sign-in or blocked screen, with no header, tabs, menu, bell or footer. The red warn banner is gone. A licence the CLI still accepts from its cache keeps opening the app offline. The CLI's own gate is unchanged. The sign-in layout fills the window and shows the app and harness versions at the bottom of the brand panel.
- **Desktop app: the Account screen is a page of its own.** It opens over the app with a way back to the screen it came from, without the header, tabs or footer, and the tabs underneath keep their unsaved edits. The switches for suspending system notifications and for starting at login in the background moved from the bell's popover into a new "Notifications and startup" group on it; the bell keeps its paused icon and a "Notification settings" link to that group.
- **OAuth sign-in callback page redesigned with the Dev Team Agents identity, light/dark, success and error states, and pt/en text.** The page the browser shows after Google, GitHub or any other provider sign-in (served by the CLI for the app and the terminal) now carries the logo, the graphite and orange palette and wording that fits both, with no external request.
- **The CLI fetches and caches the Google or GitHub avatar of the signed-in account (`devteam auth profile avatar show`).**
- **Desktop app: the Account screens show the sign-in provider's picture instead of initials.** The avatar in the header and in the Account page is the Google or GitHub photo, with the initials when there is none or it does not load. The app main process reads only a small PNG or JPEG at exactly the place the CLI names inside its avatar cache folder (opened once without following links, nothing over 1 MB or an oversized canvas), crops it to a centred 256 px square and hands the screens a `data:` image, so the renderer never sees a path and its content security policy is unchanged. The picture is asked for only once the account is entitled, and again after a profile change or a link or unlink. There is no upload yet.
- **Desktop app: the menu button moved to the left of the logo.** It is the first stop of the Tab order, opens its list aligned to the left, and keeps its place when it is hidden (first run, no CLI), so the logo does not move.
- **Parallel autopilot runs.** Several runs can be live in one project, one per branch and worktree; `start` refuses `run_active` only on an overlapping branch or worktree. `start` binds to the caller's session through a claim the PreToolUse guard stamps on that session's own `start` call, names its worktree with an absolute `--path <worktree>` (or runs from it), and refuses `not_claimed` without a claim, even when only one session is armed; the claim is cleared at the top of every attempt, so it serves one. Agent verbs take `--run <id>` and refuse `ambiguous_run` when several runs are live. The guard refuses the run-owned verbs to another session and to sub-agents, and refuses a call that repeats `--run` or `--path`, names a `--run` that is not a live run of the project, puts a `cd`, `pushd` or `env -C` before the verb, passes a `--path` outside the project, or runs a run-owned verb or `start` in a shell line that is not one plain command with literal arguments (a `$` or a backtick, `;`, `&&`, `||`, a pipe, a newline, `bash -c`, `eval`, or a wrapper such as `env -iC dir`). `start` names the run's worktree with an absolute `--path` (recommended) or from that directory as the session's cwd; a relative `--path` is read against the call's directory. `--json`: `status.runs`, `run_id` on `start` and `prime`, `run_id` and `branch` on `autopilot.finished` (additive). ADR-0095.
- **`/devteam:logo-kit` writes a full icon kit.** The kit now has `icones/` in place of the 6-file `favicon/` folder. `vetores/` holds 10 SVGs (the symbol in the main color, white and black, the app icons, the maskable icon and four badges), `png/` holds 45 PNGs from 64 to 1024 px, `favicon/` holds 27 files in three families (each with an SVG, a 7-frame ICO and PNGs from 16 to 256 px), and `web/` holds the apple-touch icon, the 192 and 512 px icons, the maskable icons, `site.webmanifest` and `trecho-head.html`, the head tags for the site. The static-site workflow's logo-kit commit now takes up to 130 files and accepts `html` and `webmanifest` as well. Each of the two is admitted only through its check: `icon-links` accepts only the icon `<link>` tags and the `theme-color` meta tag of the head snippet, and the manifest check accepts only the five fields a web app manifest needs, with local PNG icons. The `icon-links` check reads every `.html` file of the kit (at most 2048 ASCII bytes and 10 lines; each line is one icon `<link>` or the `theme-color` meta tag, with its href under `/icones/` and a type that matches the extension). The manifest check accepts only the five keys of a web app manifest, each icon with its four keys and a local `.png` name. Every workflow commit and `workflow export` also refuses a `.png` or `.ico` whose content does not start with its file signature, and the `meta-tags` check that guards the social share image is hardened the same way. A file that fails a check is left out of the commit. The logo-kit step fails when the icon kit is missing (its hidden artifact `logo-kit-icons` is `icones/web/trecho-head.html`). Spec: `skills/design/logo-kit/references/icon-set.md`.
- **Desktop app: App language in a new Settings screen.** Open Settings from the navigation menu and choose **App language**: Auto (follows the computer's language), English or Português (Brasil). The choice applies at once and is remembered on this computer.
- **Desktop app: the whole app is available in Portuguese (Brasil).** Screens, the application menu, the tray, the About window, the app dialogs and the notifications the app can translate follow the App language setting. Text without a translation shows in English. Content the command-line tool supplies, such as agent and skill names, is shown as received.
- **Desktop app: dates and numbers follow the operating system's regional format.** Money is always shown in US dollars.
- **Desktop app: App language is separate from Conversation language.** Changing one does not change the other.

### Changed
- **The routing block is now `devteam:routing v6` (ADR-0096).** One added sentence points layout-shaped tasks at the Layout Preview Gate. The health check upgrades an unedited v5 section in `CLAUDE.md` or `AGENTS.md` to v6 through `legacy-routing-v5.md`, keeping its config values; an edited one gets a WARN with the merge.
- **A static-site workflow configures dev-team-agents in the project before its first commit (ADR-0093).** The built-in project step gains a `configure` sub-step, between bind and health-check. It writes the `## dev-team-agents` routing section into CLAUDE.md (Claude) or AGENTS.md (Codex, opencode), and for Claude the pre-compact and commit-rule blocks into CLAUDE.md, create-if-absent only, so a later health check finds nothing missing. Health-check stamps `last_health_check`.
- **The `seo-optimization` skill covers more verified 2026 Google facts.** `references/monitoring.md` lists the Search Console Performance report's branded queries filter, multimodal search type and AI-powered configuration, and that an AI Mode follow-up counts as a new query. `references/schema-ecommerce-local.md` adds the one-name rule for the Business Profile name. `references/search-appearance.md` adds a section on Google favorites (preferred sources), reported as an optional finding, and the `SKILL.md` routing row for that file now lists it.
- **Desktop app: the App language control moved from the project Preferences tab to Settings.** It no longer needs a project.

### Fixed

- **A workflow run's protected-path check follows a link that resolves inside the project.** `CLAUDE.md -> AGENTS.md` or `.claude/rules -> docs/rules` is now hashed by its target's content (a linked directory is walked), so an unattended step editing the target fails the step instead of passing as an unchanged link. Links into the core store record their resolved path and are never followed, a walk behind a link is capped, and a run resumed from an older baseline keeps the old comparison (ADR-0073).
- **`devteam doctor` reports stale hook wiring on every provider.** A Claude `.claude/settings.json` matcher written by an earlier release, a Codex managed matcher that differs from the one the installer writes, and an opencode plugin copy that differs from the resolved version are each a `hooks` WARN with a `devteam sync` hint; a Claude matcher the user edited is reported as one sync keeps. The Claude hook and ask-rule checks now run in `vendored` mode too, where bind wires both. New findings are additive to the `--json` output.
- **The autopilot `not_armed` explanation follows each provider's matcher rules.** Claude Code and Codex both read a matcher of plain names as an exact list and anything else as an unanchored regex (Claude Code hooks docs; `codex-rs/hooks/src/engine/matcher.rs`). The Codex matcher already routes `request_user_input_async`, so it is unchanged.
- **A chosen `Autopilot — …` option arms the session again in a project whose hook config predates the autopilot.** Claude Code runs the consent hook only for tools its `PostToolUse` matcher names. This repository's committed `.claude/settings.json` still had the matcher from before `AskUserQuestion` was added, so `devteam autopilot start` refused with `not_armed` even after the exact label. The file is re-wired, and a test fails when it drifts from what `devteam sync` writes. A `not_armed` refusal now lists any Claude or Codex hook config whose matcher leaves the question tool out (`details.unrouted`, additive), with a `devteam sync` hint. The guard is unchanged: only the user's own command or chosen option arms a session.
- **Autopilot guard, notification and hook-launcher hardening.** `echo '...' | python3` and a python segment reading stdin are judged on the whole line, not per segment; the run-owned verb of the fail-closed branch must be the `autopilot` subcommand, so `devteam autopilot status; git push` is no longer named; the `autopilot.finished` notification's `run_id` and `branch` are kept by the queue reader as optional additive keys; the `start` claim is stamped after every other guard refusal and cleared on every `start` exit, usage errors included; a linked worktree whose main checkout holds only the `core-dir` pointer self-heals the main checkout instead of binding the worktree (Claude, Codex, opencode); the opencode plugin's main-checkout lookup expires after 30 s on a hit as on a miss. ADR-0043, ADR-0095.
- **The autopilot guard no longer refuses a file because its name contains the run records' directory name.** The records directory is matched as a path component named exactly `autopilot-runs`; a substring match refused edits to ADR-0095, whose file name starts with `0095-autopilot-runs-`. ADR-0095.
- **A stale autopilot run no longer blocks a new one.** A run past `started_at + hard_max_hours` (24 h at most) is no longer resolved, and `push`, `merge` and `draft-pr` refuse it; `start` and `status` end it as `expired` and emit `autopilot.finished`. Before, a run whose session died without a final Stop kept holding its branch and worktree. ADR-0095.
- **Hooks in a linked worktree load the main checkout's scripts.** A `vendored` bind commits `.dev-team-agents/` into every worktree, and that copy can be older than the main checkout's: in a live session, after a `cd` into a feature worktree, the autopilot consent hook, typed arming and permission deny did nothing, and `devteam autopilot start` refused `not_armed` four times. After the root walk and the nested-checkout guard accept a directory, the registered hook command (Claude Code and Codex) now loads the hook script of a linked worktree from its main checkout, found through `git rev-parse --git-common-dir`, when the main checkout has hooks or a `core-dir` pointer and `git -C <main> rev-parse --absolute-git-dir` equals the common dir (physical paths). The hook keeps the worktree as its cwd, so the secret guard, the ADR scope and gap checks, the reuse lint and session-summary detection read the worktree. The `$CLAUDE_PROJECT_DIR` fallback gets the same swap, and any failure keeps the walked directory's own hooks. The opencode plugin resolves the main checkout too and uses it only for the hooks directory and the self-heal; it spawns with `cwd: directory`. A hook edited inside a worktree no longer runs there. Existing installs get the new command on the next `devteam sync` or `bind`. ADR-0043 is amended.
- **This repository's own hook entries survive a `cd`.** The four contributor entries in `.claude/settings.json` (`scripts/hooks/pre-compact.sh`, `pre-tool-use.sh`, `session-start.sh`, `stop.sh`) were plain relative paths and failed with exit 127 after a `cd` into a subdirectory. They now walk up to the nearest directory holding `scripts/hooks/<script>` and `scripts/lib/devteam` before running it, and accept that directory only when it is `$CLAUDE_PROJECT_DIR` or a linked worktree sharing the project's git common dir; anything else falls back to `$CLAUDE_PROJECT_DIR`.
- **The autopilot consent accepts a recommended label.** The chosen `Autopilot — …` label arms the session also with one trailing `(Recommended)`, `(Recomendado)` or `(Recomendada)`. A second suffix, a translated label or other added text still disarms. ADR-0089 § 5 and § 18.
- **Two autopilot guard false positives are gone.** A `devteam autopilot start … \` call continued over several lines, and a Python segment chained next to `devteam autopilot status`, were refused as reaching the hook-only entry points. The python-reach check now judges each Python segment of a chained line alone, and falls back to the whole line when it holds a heredoc, `$`, a backtick or unbalanced quotes. ADR-0089 § 18.
- **The autopilot waiting signal is now a command, not text.** The Claude desktop app showed both waiting markers as literal text, so the agent now runs `devteam autopilot wait` as the last call of a waiting turn. It records a one-shot signal on the run, valid for five minutes; the next Stop lets the turn end, counts it and consumes the signal, including when the Stop lock was busy (read-only, not consumed). The guard allows the verb in every provider; both markers stay accepted. The guard binds the verb to the run's own session and refuses it to a sub-agent (`agent_id`, opencode `parent_id`); `--session <id>` also refuses a run of another session.
- **Autopilot: fewer false refusals and no silent stop under load.**
  - The guard no longer refuses read-only commands that send output to `/dev/null` or join streams (`2>/dev/null`, `&>/dev/null`, `2>&1`), including when `GIT_CONFIG_GLOBAL` points at `/dev/null`.
  - A Stop that cannot take the run lock within 2 s no longer ends an active run when the lock's holder is a live process that took it in the last 60 s. It reads the run read-only and continues it while neither the time budget nor the hard maximum is reached; these continuations are not counted, and a waiting stop seen this way is not recorded. A planted or stale lock does not qualify.
  - The guard now also refuses `git config --global`, `--system` and `-f <global file>` during a run, any non-null `GIT_CONFIG_GLOBAL=`/`GIT_CONFIG_SYSTEM=`, and the file writers a `2>/dev/null` used to hide (`sort -o`, `uniq`, `sponge`, `curl -o`, `wget -O`, `tar -x`, `unzip -d`, `patch` and similar). `nul` counts as the null device on Windows only.
  - On Claude Code, a sub-agent's message is never read as the session's last message, and a review marker written only inside a sub-agent is no longer found at Stop.
  - The health check keeps one list of skill locations for both of its lookups.
- **The autopilot waiting marker is now invisible in chat.** The Claude desktop app showed `<!-- autopilot: waiting -->` as literal text. The agent now ends a waiting turn with the link reference definition `[//]: # (autopilot: waiting)` on its own line, which renders as nothing; the Stop hook accepts both forms, so runs and installs that still write the old one keep working. Either form counts only as the last line of the message, each stop it allows is recorded and shown in the morning report, and a report or log never carries either as a working marker.
- **`devteam upgrade` (layout 1 to 2) no longer refuses task-board records and the telemetry queue (first seen on Windows).** A `task-board/<session>.json` file both sides hold is merged by the later `updated_at`; on equal `updated_at` the later `last_seen_at` (missing counts as 0) wins, and when both are equal the project's copy wins. A side without a finite numeric `updated_at`, or with a `last_seen_at` that is not a finite number, still refuses. `telemetry-queue.json` at the memory root takes the project's copy when it has the queue's shape (an object whose `events` is a list of at most 100 objects, and a finite `last_flush` if present); otherwise the upgrade refuses. The store's previous copy goes to the quarantine. ADR-0072 gains both rules.
- **`devteam update` no longer fails on Windows with a path over MAX_PATH.** The update extracts only the shipped trees the install uses (`INSTALLED_ENTRIES`), so the docs tree is no longer unpacked under `%TEMP%`. The CLI now gives a specific hint when a path error reports 260 characters or more. A test (`tests/test_shipped_path_budget.py`) keeps every shipped path under 120 characters, and `scripts/new-adr.sh` caps the file-name slug at 80 characters, cutting at a word boundary when a word would cross the limit. ADR files that already have a long name keep it; only new ADRs get the cap. The ADR title inside the file is unchanged. For a workaround on affected versions (2.50.0 to 2.54.0), see the Troubleshooting entry in `README.md`.
- **Autopilot works on Windows with a local-path remote and reports git failures as such.** A remote that is a Windows path (`C:\...`, `C:/...` or `\\server\share\...`) now resolves to its last two segments as `owner/repo`, no longer read as a `C:` host. A merge conflict is classified from the unmerged files, `git ls-files -u` and the `CONFLICT` lines of the merge's own output, with a longer limit on those reads, so a slow runner no longer turns it into `git_failed`; a merge that fails for another reason now reports git's exit code and its stderr and stdout tails in `details`. When git cannot read the repository at `start`, `push` or `draft-pr` (for example `fatal: bad config line`), the refusal is `git_failed` with git's error, not an unresolved base branch or a missing run branch, and a failure to read the delivery config is a refusal instead of an unchanged config. A draft PR now refuses a local-path remote with `no_remote`, since a path has no host to open it on. Git runs in the C locale so its messages parse the same everywhere, and a token in a URL never reaches the reported git output. A merge no longer refuses on Windows with "Please commit your changes or stash them" when the user's git sets `core.autocrlf=true` in its system config: the merge now gets the user's own `core.autocrlf` and `core.eol` explicitly. The autopilot delivery tests now run on Windows.
- **A completed workflow keeps every step's time and shows the total.** `devteam workflow run --resume` now emits a `step` event, with the stored status, times and message, for each step an earlier run finished, so a client that rebuilds its view from the `run` event no longer shows those steps without a time. The desktop app writes the total working time (the sum of the step times, the last attempt of a step that ran twice, without the approval steps) in the "The workflow is complete" notice, and the approval step no longer shows `0s`.
- **A workflow no longer leaves working files in the project.** A command in a workflow keeps its drafts in `.devteam-tmp/<command>/` (`interaction-patterns` § Unattended Run), and the engine clears `.devteam-tmp/` before and after every step, whatever its outcome, and when the run ends. A symlink or junction in its place is removed itself, never followed; read-only files are removed too; a folder git tracks anything in is left alone with a warning. `bind` (and the v2 `install.sh`) adds `/.devteam-tmp/` to the managed `.gitignore` block. ADR-0073 is amended. Before this, the logo kit step could leave a folder such as `.logo-kit-tmp/` at the project root.
- **The autopilot guard no longer refuses a python line because a word in it contains `arm`, `pause`, `prime` or `stop`.** A path under a worktree such as `charming-wilbur-…`, or a word like `alarm`, `warm` or `stopwatch`, on a python line that names devteam was refused. The verb now has to be a whole word, with only letters counting as part of a word, so `stop_check`, `.arm(` and `endswith('_arm')` are still refused. `defer_from_hook` is now caught on a line that does not name autopilot. Known limit: a verb cut out of a longer word by slicing or a string method passes, and a whole-word `arm` between hyphens in a path (`dashboard-arm-fix`) on such a line is still refused.

---

## [2.54.0] - 2026-12-03

### Added
- **Desktop app 0.7.0 checks for its own updates in a custom About window (ADR-0087).** The About window opens sandboxed with its own minimal preload, checks for a newer `app-v*` release each time it opens and never shows a failed check as up to date. **Update now** downloads, installs and restarts only when the running build was itself verified signed; an unsigned beta shows the newer version with a link to the release instead. The release pipeline publishes updater metadata only for a platform whose artifact passed signature verification. App updates and `devteam update` stay separate.
- **Desktop app 0.8.0 opens a project's folder from its settings header.** The app resolves the folder from the registry, checks it is still a directory and hands it to the operating system; an application bundle is revealed in its parent instead of launched.
- **Desktop app 0.8.0 adds project cost metrics.** Metrics is the first project tab, with completed-activity averages and p50/p90, all-status token and list-price cost totals, coverage, time trend, failed or interrupted cost, provider/model distribution, cache savings, the five most expensive fully priced completed activities, and usage by agent. Canvas shows the same estimated cost for an activity, its group and its session alongside tokens. Costs use public API list prices, preserve a per-request rate snapshot for new usage, label legacy current-catalog estimates, and keep partial or unknown pricing out of zero-valued totals and rankings.
- **Autopilot: an attended session can run an approved plan while you are away (ADR-0089).** `/devteam:autopilot` has `start`, `resume`, `review` and `stop`. A short attended pre-flight sets the budget and ends on one choice that is also the authorization: `Autopilot — local commits only`, `Autopilot — push the run branch`, `Autopilot — push the run branch and open a draft PR`, or `Run attended`. During the run every question is answered from your documents, decided with the recommended option in a commit of its own, or parked with the steps that depend on it, and approval prompts are denied and logged. A run never merges into the base branch, deploys, publishes or releases; it pushes its own branch, opens a draft PR and makes a sprint's integration merges only through `devteam autopilot push`, `draft-pr` and `merge`. It ends with a morning report and an `autopilot.finished` notification, and `/devteam:autopilot review` walks the decisions log. `devteam autopilot` is the CLI behind it; the run record and log are machine-local (`autopilot-runs/`). It works on Claude Code, Codex and opencode (v3 bind only; the v2 `install.sh` does not wire it), with the unverified parts listed in `docs/providers.md`. It has not yet been checked in a live overnight run on any provider (ADR-0089 § 10).
  - **Security hardening.** Push and draft PR come only from your chosen label, recorded when you choose it; a typed `/devteam:autopilot start` grants neither, `start` refuses an authorization you did not choose (`authorization_not_granted`), and in every session the guard refuses the agent a call of the hook-only verbs that arm or pause a run and any write to the run records. During a run it also denies any shell command or MCP tool that mentions push, merge, publish, deploy, release or upload, any chained recursive delete, and any change to the repository's remotes, hooks path or credential settings, and logs it as a parked item; it fails closed once it has found the run, and guards Codex `exec_command` too. The guard is best-effort: it stops an injected or mistaken one-line call, not an agent that gets round it with a script or a file it wrote under your account. Branch protection on the base branch, no force-push and a token scoped to the repository are what hold, and the pre-flight recommends checking them before you choose a push. `push` and `draft-pr` use the remote and `gh` recorded at `start` and refuse `remote_changed` or `config_changed` if the remote or its delivery git config changed; `push` and `merge` run with hooks disabled. Logged commands are cut to 120 characters, and the report escapes marker text.
  - **`/devteam:backend`, `/devteam:frontend` and `/devteam:mobile` offer autopilot** once their developer's plan is approved with three or more implementation steps.
  - **Every sprint of a multi-sprint run is covered.** `devteam autopilot start` takes one `--branch`/`--worktree` pair per sprint, and `push`, `draft-pr` and `merge` take `--branch`, so each sprint's integration branch is pushed and gets its own draft PR when your choice granted it.
  - **The routing block is now `devteam:routing v5`.** A request to work autonomously or overnight is answered with a suggestion of `/devteam:autopilot` (`$devteam-autopilot` on Codex) in every session of a project on v5 (new setups, and existing ones once the health check runs); it starts nothing by itself. The health check reports `STALE: routing v4` and rewrites an unedited v4 section in `CLAUDE.md` or `AGENTS.md` to v5, keeping its config values (an edited one gets a WARN with the merge); a v3 section upgrades straight to v5.
  - **One health-check rule for every older routing marker (ADR-0065 amendment).** The health check compares each section's `devteam:routing` marker with the installed template's and upgrades any older one through its `legacy-routing-v<N>.md` snapshot, instead of carrying one check and one fix per version. A missing snapshot gives a WARN, never a rewrite.

### Changed
- **Behaviour change.** `/devteam:sprint`, `/devteam:architect` and `/devteam:fullstack` now continue on autopilot after you approve the plan: a short attended pre-flight ends with the `Autopilot…` run choices / `Run attended`, and questions during execution are decided or parked in a decisions log you review with `/devteam:autopilot review`. Pass `--attended` (or choose `Run attended`) to keep the previous behaviour; asking in plain language for autonomous execution no longer switches modes — use `/devteam:autopilot`.
- **The app's Git tab puts the default branch, the main checkout and Files Changed first.** The default branch and main checkout rows are pinned at the top with a warm tint, local and remote branch headings have icons, and Files Changed comes before Pull Requests.

### Fixed

- **Headless runs deny every machine's secrets directory, and fail closed.** The denial is written once per spelling of the path and covers every machine folder found in the store; a path the rule syntax could misread, or a machines folder that cannot be listed, stops the run before the session starts instead of leaving the directory open (ADR-0073 amendment).
- **Unattended workflow runs now protect `.opencode/skills/` and `.opencode/plugins/`.** A step that wrote there (opencode plugins are JavaScript the next session runs) was not caught by the protected-path check, unlike the Claude Code and Codex equivalents.
- **Paths into `.dev-team-agents/skills/` that only a vendored bind has.** Link and copy binds (the default) keep skills in each provider's folder, so: the health check's gated-layout skeleton check read nothing and passed silently (it now finds `docs-templates` in the vendored tree or `.claude/skills`, `.codex/skills/dev-team-agents`, `.opencode/skills/dev-team-agents`, and reports `UNKNOWN: docs-templates skill` when none is there); the Commit Rule block the health check appends, the Codex skill-loading note, the cPanel lookup example and two lines written into project docs pointed at a missing file. A Commit Rule block already in a project's `CLAUDE.md` is reported as `STALE: commit-rule path` and its one line replaced when unedited. A test now fails when a shipped file names that tree on its own.

### JSON contract

**Contract version: `1` → `1` (unchanged).** Execution traces add optional provider/model usage segments and list-rate snapshots; task graphs add optional cost aggregates at activity, group and session levels; `devteam insights report --project <id> --json` adds the bounded `project_metrics` projection. Existing fields and commands are unchanged.

---

## [2.53.0] - 2026-12-02

### Added
- **Desktop app 0.6.0 makes Canvas activity easier to inspect.** The hierarchy shares provider, status and origin icons with cards and has a search that reveals matching descendants temporarily. Turn labels include a bounded prompt excerpt. Task details group findings by severity and explicit open, resolved, deferred, not-done or unknown disposition, while older records keep their count-only fallback. Card durations stay on one line. The optional review-detail signal is bounded, redacted and accepted only beside a valid final review marker outside quoted code.
- **The static-site workflow ends at an approved prototype and an implementation plan (ADR-0086).** It has eleven steps: a content map after the SEO guide, then after the layouts an approval step, the prototype of the chosen direction and the plan. The layout proposals are now high fidelity: real HTML, CSS and JS of each direction's home page on the design system's tokens, in a portable structure (`skills/design/site-prototype/`) that maps one to one onto the Astro boilerplate. The logo kit adds the favicon set and the design system writes a semantic `tokens.css`. The plan's first sprint sets up the project and closes the gaps the existing client sites share (lint in CI, one Node version, accessibility and per-page visual checks against the prototype, a post-deploy check); with NuviCMS it also installs the SDK at an exact version and wires it.
- **`devteam workflow status --all` lists the registered projects that hold a run (ADR-0086 § 4).** One row each, with `resumable`, the CLI's answer to whether `run --resume` continues it. `workflow status` adds `run.resumable` and, per step, `events`: the `activity`, `substep` and `finding` lines the step reported (at most 300 per step). All additive (ADR-0011).
- **The app's Resume a workflow… lists the registered projects whose run can continue**, by their name in the app, instead of opening a folder dialog. A reopened run shows each step's activity, parts and findings. The intake screen has a **Project name** field, saved for the project once the run has bound it, and the run screen's title is that name. A step that has not started is locked. The social share image step shows its images as a gallery, and the layouts step no longer renders its Markdown summary. A run the CLI refuses before its first step shows the CLI's reason, not only its exit code.
- **New commands `/devteam:content-map`, `/devteam:prototype` and `/devteam:site-plan`**, on Claude Code, opencode and Codex, each able to run unattended in the workflow.
- **Workflows can stop for a decision and take intake options (ADR-0086).** A step of kind `approval` ends the run with `needs-input` and an `approval` event carrying the validated choices; `devteam workflow answer <step> --choice <id> [--notes …]` records the user's answer and `run --resume` continues. `--option KEY=VALUE` on `workflow preflight` and `run` sets an intake option (static-site: `cms`, `none` or `nuvicms`); the run record keeps `options` and `answers`. `workflow answer` asks on every provider, so an agent never approves for the user. The app's intake screen shows the options and its run screen shows the approval.
- **`devteam git` reads a checkout's Git state (ADR-0082).** Seven read-only subcommands, all with `--json` and `--path`: `worktrees`, `status`, `branches`, `log`, `commit`, `diff` and `prs`. They never change the repository. Unavailable Git or GitHub is not an error: the read exits 0 with `available: false` and a `reason`.
- **The app has a Git tab per project.** It sits after **Environment** in the project settings and has five sub-tabs: Commits, Pull requests, Changes, Branches and Worktrees. Its reads are read-only; branch and worktree cleanup is the one write, behind a preview and a confirmation (ADR-0084). Switching worktree changes only what the tab shows, and the choice lasts for the app session.
- **`devteam git cleanup` removes stale branches and worktrees after a preview (ADR-0084).** Without `--apply` it lists the candidates, the skipped items with a reason, and a digest. `--apply` deletes only what the preview listed, refuses with `preview_stale` when the candidates changed, and never runs git over the network. Remote branches need the GitHub integration and a merged pull request. The apply form asks on every provider.
- **`devteam docker map` maps compose files outside the project root (ADR-0085).** `map --apply --file <f>` or `--clear` writes `docker.compose_files` in `project.json`, and the CLI does not commit it. `docker project` returns `files_source`, `mapped_files` and `candidates` from `infra/`, `docker/`, `.docker/`, `deploy/` and `ops/`; candidates are suggestions only. A stack started from a subfolder is attributed to the deepest checkout that contains it.
- **`devteam git cleanup` removes a merged worktree and its branch in one apply, and deletes ignored files with the worktree (ADR-0084).** A worktree with a merged branch is offered together with the branch (`branches[].worktree`); apply removes the worktree first and deletes the branch only if that succeeded. Git-ignored files (`.env`, logs, keys, uploads) no longer block a worktree: they are deleted with it and cannot be recovered. Uncommitted changes still block. New fields: `worktree_status` (every linked worktree, merged or not, and why it is not eligible), `branches[].worktree`, and `worktrees[].ignored_files`, `ignored_count`, `ignored_truncated`, `ignored_nested_repos`.
- **`devteam git prs` returns a `body`** for each pull request, sanitized, so the app can search it.
- **`devteam docker stop` and `down` report `skipped`** for a contained stack without a compose file (`no_compose_files`). It is not a failure, and the exit code does not change.
- **The two new writes ask on every provider.** `git cleanup --apply` and `docker map --apply` carry the provider ask rules (ADR-0032, amended), on Claude, opencode and Codex.
- **Desktop app 0.5.0 settings and Git/Docker tabs (requirements 1–16 of the project-settings plan).** Integrations open from cards in a grid, with a modal editor. The credentials path is shown relative to the project. A project without Docker gets a neutral state with a Map compose files dialog, and a starting Docker daemon gets a retry card. Worktree stacks are grouped in the Docker tab, and a Docker icon on a worktree opens its group. The Git sub-tabs are reordered and carry Octicons with an orange active indicator. Pull requests are searchable and open in a dialog. Rows toggle Changes and Commits. Branch and worktree cleanup each have a preview dialog.
- Plugins can declare an `instructions` Markdown file. While the plugin is enabled, `devteam` keeps its text in each bound provider's `CLAUDE.md` / `AGENTS.md`, between `<!-- devteam:plugin <name> -->` markers, written on `bind`, `sync` and `plugin enable`, removed on `plugin disable` and `unbind`, and reported by `doctor` when missing or out of date (ADR-0083). CodeGraph ships one, so agents and subagents know the index exists.

### Changed
- **The app's project name is edited in the Settings title.** The Name field and its Save and Reset buttons are gone: click the title, type, then Enter saves and Esc cancels; an empty name goes back to the folder name.
- **`/devteam:layout` writes a `layouts/` folder instead of one self-contained page.** The folder and `layout-directions.json` sit beside the `layout-proposals` doc and are committed; the client's photos go to the git-ignored `layouts/assets/client/`, and images are not on the step's commit allow-list. An earlier `layout-proposals.html` is archived with the rest of a run as `-v<N>`. JSON: `workflow list` adds `options` and the `approval` step kind, `workflow status` adds `options`, `answers` and an approval step's `choices` and `preview`, and the run stream adds the `approval` event; all additive (ADR-0011). The layouts step's `layout-proposals.html` artifact key is gone, replaced by `layouts-page` and `layouts`.
- **A static-site run started before this release resumes from the content map (ADR-0086 § 4).** A run whose steps are the new definition's with some missing is brought up to the new list on `--resume`, even when it had completed: the steps before the first added one stay done, and every step from there on runs again, because later steps read what the added ones write. A run whose steps cannot be matched is still refused.
- **The layouts and prototype commits check model-written HTML, JS and CSS (ADR-0086).** Each page must carry, first in its head, the prototype Content-Security-Policy (`default-src 'none'` with only the page's own files and the web fonts allowed), and nothing may load or send outside the project apart from the font import in `shared/fonts.css`; the page is read the way a browser parses it, entities decoded. A file that fails stays out of the commit and the export.
- Enabling CodeGraph removes the retired `GRAPHIFY:` line from the `## dev-team-agents` section and moves `plugin-settings/graphify.json` to quarantine. The health check's v3→v4 routing rewrite no longer carries `GRAPHIFY` over.

### Fixed
- **The governed-path ADR reminder no longer blames a session for another session's files.** A new PostToolUse hook, `05-session-touched.sh`, records each edit's path under the session id in the machine-local state dir. `03h-adr-scope-check.sh` removes from the checkout's touched set the paths that only other sessions recorded for the same tree, so files another session left dirty or committed in the same checkout no longer trigger the reminder, and its later edits no longer re-trigger it: the warn-once marker is now per session. A path nobody recorded (a shell edit) still counts, and a Stop payload without a session id keeps the previous checkout-wide behavior. Applies to Claude Code, opencode and Codex; a sub-agent's edits count for the conversation that started it (the opencode plugin now sends `root_session_id` on an edit's post-tool-use payload; refresh the copied plugin with `devteam sync`), while a session id that changes mid-work (`/clear`, a resumed session) is a known gap (ADR-0039 amendment).

### JSON contract

**Contract version: `1` → `1` (unchanged).** Task graphs and execution traces add optional prompt excerpts, evidenced prompt origins and structured finding details. The existing finding count remains the actionable count; explicit resolution history does not increase it. The Git, Docker and workflow additions described above preserve their existing read contracts and provide additive fields and commands.

---

## [2.52.0] - 2026-11-30

### Added
- **`devteam docker` tells which Compose stack belongs to which checkout (ADR-0081).** `devteam docker project`, `status`, `doctor`, `usage` and `logs` read the engine through the `docker` binary and attribute a stack only by its `working_dir` label, never by its name. `devteam docker stop` runs `compose down` without `-v`; `devteam docker clean --orphans` previews the isolated worktree stacks whose worktree is gone and removes them only with `--apply`. Both writes need a local engine and are behind ask rules on every provider. Docker absent or the daemon down is not an error for reads (`available: false`). The session start names this checkout's running stack and any orphans, `/devteam:up` shows the stack status, `/devteam:down orphans` runs the same preview, and the app has a per-project **Environment** tab. The `local-environment` skill and the worktree Docker isolation reference delegate stack identity, stop and orphan cleanup to it.
- **A session waiting for you raises a notification (ADR-0080).** `session.waiting` reads `"<session>": <question>` when a question tool runs, or `"<session>" is waiting for your approval to run <tool>: <command>` when an approval prompt opens, on Claude Code (`AskUserQuestion`, `Notification` `permission_prompt`), Codex (`request_user_input`, `PermissionRequest`) and opencode (`question`, `permission.asked`). Once per prompt, never in an unattended workflow run. Codex asks you to approve the new project hook in `/hooks`. New hook-only `devteam tasks waiting`.
- **`/devteam:og-image` and a social share image step in `static-site`.** The step runs after the design system and before the layouts. It writes `og-image/` beside the `brand-guide` doc: an `og-image.png` sized per the share-preview rules (`skills/design/seo-optimization/references/share-preview-rules.md`) with the briefing's headline and CTA line, the logo master and the brand colours, the editable `og-image.svg`, and `og-tags.html` with the image's `og:image*` tags, `twitter:card` and `twitter:image:alt`. The directory is overwritten on each run, but uncommitted changes in it are never overwritten: the step stops instead. The commit runs an opt-in HTML meta-tag check, so `og-tags.html` is committed only when every non-empty line is one escaped `og:` or `twitter:` meta tag and every URL-valued property is https.

### Changed
- **Share-preview rules have one home, and the SEO guide specifies share tags.** `skills/design/seo-optimization/references/share-preview-rules.md` holds every Open Graph and Twitter Card text length, tag and image rule, each marked Official or Heuristic with its source; the audit (`share-preview-check.md`) takes its thresholds from it. The audit's `og:description` threshold moved from about 160 to 80–125 characters: no platform sets a 160 limit, and the checkers that flag share descriptions warn above 125. The SEO guide now specifies `og:` and `twitter:` text tags per page type and a home `<head>` example.
- **A release no longer runs the whole CI a second time (ADR-0079).** Pushing a tag ran every CI job again on a commit `main` had just tested; `release.yml` now waits for that `main` run instead (`ci-passed`) and builds nothing unless it ended green, so a release can no longer publish beside a red CI either. A tag on a commit `main` never tested is refused. The tag's name is checked by its own small workflow, `tag-name.yml`. Runs of `main` are no longer cancelled by a newer merge, so every commit a release can tag gets a verdict.
- **Jobs that never got a runner are re-run by themselves.** `ci-retry.yml` re-runs the failed jobs of a CI or Release run when every one of them failed with "not acquired by Runner", up to attempt 4. A failing test is never retried.
- **CI asks for fewer macOS runners.** The three macOS provider-contract jobs, each under a minute of work, are one job that runs the three providers in turn and names the failed ones; Linux keeps one job per provider.
- **The context-window notices name their session (ADR-0080):** `"<session>" is at ≈62% of its context window…`, with the session title cut to 15 characters.
- **Notifications have new titles, texts and click actions (ADR-0078).** Banners read `<project> | Dev Team Agents`, or `Dev Team Agents` for `update.available`, `update.applied` and the backlog summary. A click on `update.available` opens an update banner whose **Update now** button runs `devteam update`; a click on `health_check.never` opens the project and runs `devteam doctor <path>`, and the project page has a **Health check** button. The app asks GitHub for the newest release (`devteam update --check`) when its main screen opens. `devteam doctor <path>` now records `last_health_check`. New texts for `update.available`, `update.applied`, `docs.session_summary_stale`, `health_check.never` and `session.uncommitted`, in English, Portuguese and Spanish. Catalog: `docs/notifications.md`. App version 0.3.0.

### Removed
- **Three notifications are no longer raised:** `symlinks.broken` (the agent still gets the `[DEVTEAM:SYMLINK_BROKEN]` marker), `docs.project_stale` and `health_check.stale`.

### Fixed
- **A release no longer ends red on the Homebrew formula PR.** The `open-formula-pr` job of `release.yml` tried to open a pull request with the formula bump, which the organisation does not allow GitHub Actions to do, so every `vX.Y.Z` run failed there even when everything it published was fine. The job is removed: `packaging/homebrew/devteam.rb` stays a template on main, as its tests require, and the verified formula goes only to the tap. `packaging/README.md` and ADR-0028 no longer ask for that permission or for a formula PR to be merged. The `release/homebrew-formula-*` branches earlier releases pushed are left in place.
- **The code-sent message tells the user to wait a minute before asking again** (`auth otp start`, `auth password reset --send-code`). It stays identical for known and unknown addresses.
- **`auth login --google/--github` and `auth profile link` refuse a provider the account service has disabled** before opening the browser: exit 3, `details.reason: "provider_disabled"`, with a hint to use `devteam auth login --email`. One `GET /auth/v1/settings` per sign-in; any failure of that call proceeds as before.
- **`devteam auth status` reports `environment: "test-seam"` while the test seam is active**, instead of the configured environment. Key and shape are unchanged; outside the seam the value is the configured environment as before.

### JSON contract
Written under this fixed heading because ADR-0014 § 2 step 3 requires it whenever an output shape or an exit code moves. **Contract version: `1` → `1` (unchanged).**

- **New `devteam docker` group (`project`, `status`, `doctor`, `usage`, `logs`, `stop`, `clean`), each with `--json`.** Additive; a read with no usable engine exits 0 with `available: false` and a `reason`, a write exits 3 (ADR-0081).
- **`auth login --google/--github` and `auth profile link` can exit 3 with `details.reason: "provider_disabled"`.** A new reason under an existing exit code; `auth status` may report `environment: "test-seam"` under the test seam, same key and shape.
- **New hook-only leaf `devteam tasks waiting --json` (`{kind, label, tool, text, more, key}`).** Additive; nothing existing changes shape. The queue gains the `session.waiting` code (ADR-0080).
- **Notification queue records (`devteam notifications list/watch --json`): the `code` values `symlinks.broken`, `docs.project_stale` and `health_check.stale` are no longer produced.** The record shape is unchanged; a client that switches on those codes never sees them again (ADR-0078).

---

## [2.51.0] - 2026-11-30

### Added
- **The app creates a static-site project and runs its first six steps by itself.** *New project > Static site* asks once, in five numbered cards, for the folder and the GitHub repository, the AI tool and the bind type, the client's briefing files and the logo references, checks that everything is ready (the AI tool signed in included, with the steps to sign in when it is not), and then runs project setup (bind, health check with repairs, GitHub repository, bootstrap commit), the client briefing, the SEO guide, the logo kit, the design system and three layout proposals, showing each step's progress: the log says what each call did, and a line opens to show the command behind it. The briefing is shown on screen when it is done, with buttons to reveal it in the file manager and to copy it. A generated page opens in a preview window of the app with no network access, never in the browser. The logo kit's images appear as cards with a download each, and one button saves the whole kit as a zip. A run that stops can be resumed. While a run is going, `devteam sync`, `bind`, `unbind`, `migrate` and `upgrade` leave its project alone (`sync --all` and `update` skip it and say so; an opencode or Codex installer run by hand there exits 4 and writes nothing), because moving the project to another core version under a run would fail the step in progress. The project folder has to be new or empty, so the first commit never carries files that were already there. The same workflow runs from a terminal with `devteam workflow run static-site` (ADR-0073). App version 0.2.0. The intake screen has no list of checks: each card validates itself as soon as a folder is chosen, the GitHub repository is an account or organization picked from a list plus a name, and a chosen file opens from its card, in a preview window of the app for images, audio and PDF and with the system's default program for the rest.
- **`/devteam:seo-guide` writes the SEO guide for a site before it is built.** From the client briefing, `seo-specialist` writes one document: search intents with keyword hypotheses, the pages the site needs, guidance per page type, the structured data plan, local presence, AI answers (AEO and GEO, as sections of the same guide), the technical baseline, what to measure and the open items for the client. Search terms are marked as hypotheses: nothing in it is presented as researched, and it promises no ranking. An existing guide is kept as a numbered version. It is the third step of the static-site workflow, and the layout proposals read it. `/devteam:seo` stays the quality gate for pages that exist.
- **`devteam workflow` runs a project workflow and streams its progress.** `list`, `preflight`, `run`, `status`, `artifact` and `export` are new; `export` saves one generated file, or a zip of a generated folder, where you say. A workflow is a definition file under `scripts/lib/devteam/workflows/`, so a new project type needs no app change. `run` creates the GitHub repository through the connected integration and pushes the first commit without the token ever reaching argv, the remote URL, `.git/config` or a git hook. Claude Code and Codex can run workflows; opencode is refused at preflight until it has a bounded mode that runs shell commands. An agent that tries to start `devteam workflow run` in a normal session is asked first, on every provider. A run must be written as `devteam workflow run …` with every option after those words, the form the approval prompt of each AI tool recognises.
- **Commands can run unattended inside a workflow.** With the `[DEVTEAM:UNATTENDED]` marker a command takes the defaults it declares, stops instead of guessing on any other question, and never overwrites a document, publishes or records an approval. Outside a workflow nothing changes: the Plan Gate and every question stay. In that session the Stop and pre-compact hooks do not ask for a session summary, and the user's own settings and approval rules are left out (`--setting-sources project` on Claude Code, `--ignore-user-config --ignore-rules` on Codex).
- **`/devteam:logo-kit` rebuilds a client's existing logo into a kit.** From one reference it writes a vector master, the horizontal, vertical, symbol, monochrome, positive, negative and transparent versions that apply and a color board, in a committed `kit-logomarca/` directory. The kit holds images only: `/devteam:design-system` reads the board and is where the colors are written down. Every PNG is rendered from its SVG, and a version that does not apply to the mark is left out and explained. On Claude Code the finished kit opens as a private Artifact unless `--local` is passed.
- **CodeGraph replaces Graphify as the code-structure plugin.** `devteam plugin enable codegraph` indexes the code into a local `.codegraph/` (ignored by git) and adds CodeGraph's MCP server to every provider the project is bound to, Claude Code, opencode and Codex alike, with its telemetry off. Agents query the graph instead of reading a graph file, and the server keeps the index current while a session runs. `devteam tools install codegraph` installs the pinned release bundle, checked against its sha256 (ADR-0075).
- **A plugin can declare an MCP server.** The manifest's new `mcp` field names the server, its command, arguments and environment. `bind`, `sync`, `plugin enable` and `plugin disable` write or remove it in `.mcp.json`, `.opencode/opencode.json` and a fenced block of `.codex/config.toml`, touching nothing else in those files, `unbind` takes it out, and `doctor` reports one that is missing. A same-named server you defined yourself is reported and left alone.
- **The SEO skill explains SEO, AEO, GEO, AIO, SXO and AX.** A new reference says which of these terms a search engine defines (only SEO), what each can really be tracked by, and maps the items common "modern SEO" frameworks list to the rules that already cover them, or marks them as having no primary source.
- **Four more of Emil Kowalski's design skills are vendored, and `emil-design-eng` is updated.** `review-animations` (strict motion review), `break-ui` (stress-testing UI with realistic worst-case data), `mobile-native` (web apps that feel native on a phone) and `animation-performance` (animations that drop frames), routed to the frontend, QA and design agents. The `emil-design-eng` pin now carries the upstream fixes to wrong animation APIs.
- **The security checklist covers LGPD on its own terms.** It separates LGPD from GDPR: 3 business days to notify the ANPD of an incident instead of the GDPR 72 hours, the 15-day deadline for a data subject's full declaration, the encarregado or the small-agent channel, records and impact reports, international transfers and the Estatuto Digital da Criança e do Adolescente. The ISO 27001 skill no longer gives 72h for the ANPD.
- **`/devteam:layout` proposes three flow-only layouts from a client reference folder.** It reads the briefing, inspiration images and logos, plus the project's own briefing and design docs, and writes a record and one wireframe page with three distinct directions, each with a full desktop and a full mobile flow, for the client to approve, with no site code. Each run keeps the earlier one as a numbered version. The page stays a local file unless you pass `--publish`, which publishes it as a private Artifact on Claude Code, and it stays out of git because it embeds the client's assets. It recommends running on the most capable model at high effort, without changing your session.
- **`/devteam:design-system` writes one self-contained design system document from the client's logo.** It runs the same brand-image analysis as `/devteam:brand`, but the result is a single `design-system-full` doc with values, reasoning and the AI image layer together, handy to hand to a designer or an image generator. A briefing is optional context. When `brand-guide` or `design-system` already exist, it asks first and writes a dated snapshot that defers to them (ADR-0067).
- **`/devteam:briefing` plans a project from the client's filled-in form, and `/devteam:brand` handles the visual identity.** `/devteam:briefing` resolves the form (a path or an attachment) and runs the `/devteam:plan` flow with the form as the top reference. `/devteam:brand` builds the brand guide and design system from the logo as its own step.
- **Setup creates the GitHub repository when GitHub is the tracker.** After one confirmation it creates the remote (private by default), wires `origin` and enables Issues, instead of asking you to do it. It pauses only for `gh auth login`.
- **QA audits mobile apps against App Store and Google Play review before submission.** A new skill, `store-submission-compliance`, lists the causes that get builds rejected again and again: a staging backend, a missing purpose string or privacy manifest, no in-app account deletion, digital goods sold outside store billing, a target API below Play's floor, sensitive Android permissions, a Data safety form that does not match the SDKs. It splits the audit into what the code shows and what only a person can prove on the release build (demo account, live backend, review notes, screenshots, deletion on a device), and ends with `CLEAR`, `BLOCKED` or `NOT CHECKED`. `qa-specialist` runs it for an iOS or Android release and `/devteam:release-qa` reports its verdict. The rules also apply before the gate: its Build It Right table lists what a feature must ship with (deletion with any sign-up, a usage string and a "Continue" pre-prompt with any permission, store billing and restore with any paywall, consent before personal data reaches an AI service), `product-analyst` records those as requirements, `ui-ux-designer` designs paywalls and permission screens to them, `mobile-developer` loads the skill before writing code, and every code reviewer runs its checks on a diff that touches such an area, with a critical finding blocking the pull request. Each volatile fact carries its Apple or Google source and the date it was verified. The skill is written from those primary pages, not vendored, because the closest open project's licence would pass a revenue royalty to every installed project (ADR-0070).

### Changed
- **Old core versions are removed by themselves (ADR-0076).** `devteam update` now runs `store gc --apply` after it syncs, and the desktop app runs it in the background a few minutes after it starts and then at most once a day, never while a workflow runs. `--no-gc` keeps every version. `gc` also keeps more than before: each checkout's last-synced version, worktrees included, so a checkout whose sync failed is not broken by the cleanup; every version newer than `current`, so an update installed without activating survives; and the newest version older than `current`, so `devteam store use` can still roll back. The `update` result gains a `gc` field. Every provider.
- **Context-window notifications measure against the model that runs (ADR-0074).** `model_max_tokens` now defaults to `0`, which means auto: the window comes from the provider when it reports one (Codex's rollout), from opencode's model cache, or from a new catalog of Claude models (`scripts/lib/model-context.json`), and 200000 only when the model is unknown. A Claude session on a 1M model no longer warns at about 11% real use. A number you set, 200000 included, still wins, and no stored preference is rewritten. Codex sessions get a real token count instead of the turn-count estimate, and the opencode plugin now names the model in its Stop payload. In the desktop app an empty context-window field, or the new **Auto** preset, stores `0`. Every provider.
- **`/devteam:brief` reads several briefing files.** It takes one or more `pdf`, `docx`, `txt` or `md` files instead of one PDF form, names the source file beside each quoted answer, and lists two files that disagree under Open Items.
- **`/devteam:brief` is business-only.** It writes the client briefing and stops; the brand image is no longer one of its inputs. Run `/devteam:brand` for the logo, colors and tokens.
- **`/devteam:explain` teaches the concept.** Each term now covers the expanded acronym with its translation, origin, what it is, the problem it solves, how it works, an example, what it is often confused with and when to use it. The project link is a one-line note.
- **The React Native, Flutter, iOS and Android skills no longer carry their own store checklists.** Their store-review items moved to `store-submission-compliance`; what stays is the release build itself (signing, versions, icons, R8).
- **New preference defaults.** `orchestrator_default` `false` → `true`; `context_window_percent_limit` `60` → `65`; `worktree_active` `true` → `false`; `review_gate_mode` `"ask"` → `"auto"`. Projects that never set these keys explicitly pick them up on their next `devteam update` or `sync`, which re-resolves `resolved/preferences.json`; no user layer is rewritten.
- **`recall_active` is no longer an opt-out.** The prompt-recall hook ignores `recall_active: false` and the desktop app hides the key. Stored values are left untouched. Default stays `true` (ADR-0048 amended).
- **`.dev-team-agents/credentials.local.json` is created from the template when absent (ADR-0077, supersedes ADR-0024 § 3).** `devteam bind`, `sync`, `update` and `doctor` create it only when git ignores the path, after legacy relocation, and never overwrite it or fail the command. The v2 installers do not create it.
- **Desktop app:** the project settings header shows the bind mode badge.
- **CI runs on the Node 24 majors of the GitHub Actions it uses.** `checkout` 7, `setup-python` 7, `setup-node` 7, `upload-artifact` 7 and `download-artifact` 8, SHA-pinned where they were before. They need runner 2.327.1 or later, which every GitHub-hosted runner has; a fork that runs these workflows on self-hosted runners has to update them first.

### Existing projects
- A v3 project that never set these keys gets the new defaults on its next `devteam update` (or `devteam sync`). To keep the old behavior, pin the value in a global or project layer: `devteam prefs set <key> <value>`, for example `devteam prefs set worktree_active true`.
- `orchestrator_default` writes `"agent": "orchestrator"` into `.claude/settings.local.json` on Claude Code only, and only when `agent` is absent there. Set it to `false` to keep the old behavior.
- v2 `preferences.json` files already hold every key and keep their values.

### Removed
- **BREAKING, in a minor release: the Graphify plugin is gone, without the usual deprecation release or a major version.** The `graphify` plugin, the `graphify-setup` skill, the `graphify` tool pin, the `02-graphify-hint.sh` hook and `scripts/graphify-refresh.sh` are removed, and `/devteam:install`, setup and the health check offer CodeGraph instead. Nothing in a project is deleted: `plugin-settings/graphify.json`, `user-data/graphify.json` and `graphify-out/` stay, along with the ignore lines that cover them, and `bind`, `sync` and `doctor` report that nothing reads them any more. To switch, run `devteam plugin enable codegraph`, then remove `graphify-out/` when you no longer need it (ADR-0075).

### Fixed
- **`devteam backlog lint` names task fields joined on one line instead of reporting them missing.** A sprint task written as `**Type**: Spike · **Agent**: … · **Wave**: A` had every field after the first silently dropped, so lint warned "no Wave field" and an unreadable `Status`, and a dropped `Depends on` made a blocked task look ready. Lint now reports one ERROR per task naming the lost fields and telling the author to put each `**Field**:` on its own line; the `backlog-template` skill states that rule. The `/devteam:sprint` pre-flight reports lint findings as worded and no longer blames, or proposes migrating, a legacy backlog outside `docs/backlog/sprints/`. Every provider.
- **Auto-update no longer replaces a bound project with a v2 install.** With `auto_update` on and a release newer than the local core, the session-start hook downloaded `install.sh` and ran it inside projects bound by the `devteam` CLI, on Claude Code, opencode and Codex alike. It deleted `.dev-team-agents/project.json` and put a vendored v2 tree where the bind was. `install.sh` now refuses a bound project before it downloads or writes anything, which also stops hooks from releases already installed, and the hook itself only notifies there and names `devteam update`. A project that was already replaced is not repaired by this release: run `devteam migrate --apply` there, which restores `project.json` and moves the v2 tree to quarantine, then `devteam upgrade --apply` (ADR-0071).
- **A project recovered with `devteam migrate` gets its committed `project.json` back, and `devteam upgrade` no longer refuses it.** The restore rebuilt the file from the registered id alone, so a project on the `gated` docs layout came back on `development`, and any extra `context_paths` were gone. `bind` and `migrate` now restore the last committed copy when its id is the registered one, and say so when there is none. The upgrade that follows used to stop with "files already exist in the data store", because the store still held the memory from before the project was replaced. It now merges what it has a rule for: session summary entries from both sides, `.jsonl` lines, the keys of `state.json`, `notifications-seen.json` and `command-usage.json`, and the newer cache markers. The store's previous copy of every merged file goes to quarantine first, and the preview lists each file with its rule. A file with no rule, `preferences.json` included, still refuses and nothing is written (ADR-0072).
- **`devteam upgrade` refuses a checkout that has no claim on the project.** The command read the `project_id` from the project and never asked the registry, so a fork or a second clone, which carries the same committed id, had its memory copied into the original project's store whenever no file name collided, and got pointers into that store. `bind` already refused that checkout. `upgrade` now refuses it too, with the same error, on the preview and on `--apply`, while the bound path exists. When no live directory holds the id and the store already has data for it (the project was moved or unbound, its volume is away, the store was imported), `upgrade` asks for `devteam bind` first. A linked worktree is recognised from the bound checkout's own git and is still copied, never merged; a project the store has never seen upgrades as before (ADR-0072 decision 7).
- **`devteam migrate` clears the dot entries the release archive carried by mistake.** The nested `.dev-team-agents/.dev-team-agents/` and the `.gitattributes`, `.gitleaks.toml` and `.gitleaksignore` beside it now go to quarantine with the v2 tree, where they used to be reported as unrecognised and left behind.
- **The release archive no longer carries this repository's own `.dev-team-agents/`.** Every v2 install received it as a nested `.dev-team-agents/.dev-team-agents/`, with this repository's `project.json` and a `core-dir` holding a path from a maintainer's machine, next to the repository's `.gitattributes`, `.gitleaks.toml` and `.gitleaksignore`. All four are now left out of the archive and removed by the installer's strip step, and the installer's root allowlist covers dot-prefixed entries, so a dotfile added to the repository later cannot ship the same way.
- **A downloaded installer no longer loads helper scripts from the temp directory.** `update.sh`, `rollback.sh` and auto-update run the downloaded `install.sh` from the system temp directory, and it sourced `lib/python.sh` and `lib/state.sh` from beside itself. On Linux that is `/tmp/lib/`, which any local user can create. The installer now sources a sibling only when the directory, its `lib/` and the file are owned by the current user and not writable by anyone else. macOS was not exposed (its temp directory is per-user).
- **The session banner, `/devteam:version` and the daily tip no longer promise auto-update in a bound project.** The banner and the version command print `Auto Update: No (devteam update)` there, and the tip now points at `/devteam:update`.
- **The desktop app no longer offers `auto_update` as a switch.** Project Settings showed "Update automatically" behind a consent dialog and the Projects table had an `Auto-update` column, but the app manages bound projects only, where the key does nothing: the session-start hook notifies and names `devteam update` (ADR-0071). The row and the column are gone, the consent dialog covers telemetry alone, and the app's main process refuses a set or unset of the key before running the CLI. `devteam list --json` still carries the value. A stored `true` has no effect; `devteam prefs unset auto_update --scope project` removes it. App version 0.1.7.
- **`curl … | bash` installs work again.** Since 2.49.0 the installer looked for a helper beside its own file using a variable that is empty when the script arrives on a pipe, and stopped with `BASH_SOURCE[0]: unbound variable` before doing anything. `bash <(curl …)` and `update.sh` were not affected.
- **The release now validates its winget manifests.** The winget manifests declared ManifestVersion 1.12.0, the `windows-latest` runner ships winget 1.11, and upgrading winget there failed on every release (no NuGet provider, then `0x80073CF1` registering the App Installer bundle), so the manifests were never validated. They now declare 1.10.0, which requires the same fields and which the runner's winget validates as it is; the upgrade step is gone, replaced by a check that names the fix if an image ever ships an older client.

### JSON contract
Written under this fixed heading because ADR-0014 § 2 step 3 requires it whenever an output shape or an exit code moves. **Contract version: `1` → `1` (unchanged).**

- **`devteam upgrade --json` gains `merges` and `bound_here` (plan) and `merged`, `merged_backup` (`--apply`).** `merges` lists the files that will be merged into the copy the store already holds, `bound_here` says whether the registry binds this `project_id` to this path, `merged` lists what was merged and `merged_backup` is the quarantine directory with the store's previous copies, or `null`. Additive. **`collisions` is narrowed:** it lists only the files that block the upgrade, no longer every file that exists at the destination. A non-empty `collisions` still means `--apply` exits 4, so no deprecation window applies (ADR-0072).
- **`devteam upgrade` and `devteam upgrade --apply`: exit 0 → 4 and exit 0 → 2 for a checkout with no claim on the project.** Run from a checkout whose `project_id` the registry binds to another path that still exists, the command now exits **4** with `details: {project_id, bound_path, new_path}`. Run where no live path holds the id and the store already knows it, it exits **2** with `details.reason: "not-bound"`. Both completed at exit **0** when no file name collided, and wrote the checkout's memory into a store that already held a project's. `bind` refused the first case already. The old code was a wrong answer at exit 0, so these are corrected exit codes under ADR-0014's carve-out and move no contract number. A linked worktree, and a project the store has never seen, keep their exit codes (ADR-0072 decision 7).
- **`devteam upgrade --json`: file names under the legacy memory directory use `/` on every platform.** `machine_local`, `retained`, `collisions`, `merges`, `merged` and `details.collisions` name files relative to that directory. On Windows a nested file came out with `\` (`.tree\config`); it now reads `.tree/config`, as it always did on macOS and Linux. Absolute paths (`path`, `destination`, `state_destination`) keep the platform's own form. No field is added or removed.
- **`devteam bind --json`: the refusal of a second checkout gains `details.new_path`.** The exit-4 error for a `project_id` already bound to another live directory carried `{project_id, bound_path}`; it now also names the checkout that was refused. Additive.
- **`devteam plugin list/show --json` gains `mcp_server`, `plugin enable/disable --json` gains `mcp`, and `bind`/`sync --json` gain `plugin_mcp`.** `mcp_server` is the server a plugin's manifest declares, or `null`; `mcp` and `plugin_mcp` are `{changes: [{provider, file, server, action}], problems: [{provider, file, error}]}`. Additive (ADR-0075).
- **`devteam tools list/install --json`: `graphify` is no longer listed, and `codegraph` is.** A tool entry is not a store schema; the row set follows `tool-pins.json`.

---

## [2.50.3] - 2026-11-25

### Fixed
- **The desktop app's signed macOS build no longer fails at keychain setup.** `electron-builder` 26.15.3 passed the certificate's password, not its temporary keychain's, to `security set-key-partition-list`, so every build with `MAC_CSC_*` secrets failed with `SecKeychainUnlock: The user name or passphrase you entered is not correct` and app-v0.1.2 published nothing. The app now builds with `electron-builder` 26.17.0, which carries the upstream fix. App version 0.1.3.
- **The release's notarisation check no longer rejects a correctly notarised app.** `verify-mac-notarised.sh` piped `codesign -dvv` through `tee` into `grep -q` under `pipefail`; `grep -q` exits at the first match, `tee` died of SIGPIPE, and the Developer ID check failed on an app that `stapler` and Gatekeeper had just accepted, so app-v0.1.3 published nothing. The output is now captured and matched in the shell. App version 0.1.4.
- **The app release publishes after both builds pass.** The `app-publish` job has no checkout, so `gh` could not tell which repository to publish to (`fatal: not a git repository`) and app-v0.1.4 published nothing although its dmg was signed and notarised. The job now names the repository through `GH_REPO`, and it retries publishing the draft instead of leaving it one when a fresh draft is not yet found by tag. App version 0.1.5.
- **All four bind modes work on Windows without Developer Mode.** `link` mode needed `os.symlink`, which Windows refuses without that setting, so the mode the app recommends failed with "this filesystem cannot create symlinks" and `vendored` crashed. Link mode now creates NTFS junctions there, which need no privilege, and the opencode and Codex installers try one before copying; `vendored` vendors real trees instead of relative links. Every place that removes a bind artifact now recognises a junction as a link, so the store's files are never moved or deleted through one (ADR-0069).
- **`bind` and `start` replace bind links committed from another machine.** A project bound on one machine and committed carries absolute links into that machine's core store (`…/dev-team-agents/core/versions/2.49.1/agents`); a Windows checkout without symlink support writes each as a plain file holding that path. `bind` refused it as "not created by dev-team-agents", with no repair to offer, so the desktop app's first task failed on such a project. A link or link stub whose target names a tree in any core store is now treated as a bind artifact: a link is recreated and a stub is moved to quarantine, for Claude, opencode and Codex (ADR-0068). `bind` now also warns about bind artifacts git still tracks, with the `git rm -r --cached` command, and returns them as `tracked_artifacts`.
- **opencode and Codex bind from the desktop app on Windows.** The app passed the CLI a fixed list of environment variables without `ProgramFiles`, so the CLI never tried `C:\Program Files\Git\bin\bash.exe` and every opencode or Codex bind and migrate failed with "bash is required ... but was not found on PATH" on a machine with Git for Windows installed. The app now passes `ProgramFiles`, `ProgramFiles(x86)` and `ProgramW6432`. The CLI also finds Git Bash beside the `git.exe` on PATH (Git for Windows puts only `cmd` there), and the error now says where it looked. Every lookup step accepts an absolute path only, so a `bash.exe` in the project folder is never run.
- **The onboarding "Copy command" button copies again.** The app denied every web permission, `clipboard-sanitized-write` included, so `navigator.clipboard.writeText` was refused on every platform and the button only showed "copy it by hand". The clipboard write is now granted to the app's own main frame and nothing else; reading the clipboard and every other permission stay denied. App version 0.1.6.
- **Dropdown lists are readable in the dark theme on Windows.** No `color-scheme` was declared, so Windows opened a `<select>` list on a light grey surface with the light theme text on it. The dark theme now declares `color-scheme: dark`, and options take the popover colours in both themes.

## [2.50.2] - 2026-11-24

### Fixed
- **The installed CLI ships every data file it reads.** The Windows installer, the Homebrew formula and `scripts/install-cli.sh` copied an explicit list of `scripts/lib` files that left out `stack-signals.json`, `first-task.json`, `commands.json`, `command-map.json`, `global-skill-roots.json`, `credentials-local-template.json` and `credentials-local-legacy-blanks.json`, so `devteam detect` and `devteam start` failed with a `FileNotFoundError` (exit 3) in an installed CLI. All three now ship them, and `tests/test_cli_lib_packaging.py` derives the list from the code so a new file the package reads fails the suite until every installer ships it.
- **The desktop app writes its schema declaration on Windows while the file is open elsewhere.** Replacing `client-schemas.json` (and the app's `settings.json`) by rename failed with `EPERM` when an antivirus scan or a running `devteam` call held the file, and the app then refused every command that writes. The rename is now retried for about a second on `EPERM`/`EACCES`/`EBUSY`, and a declaration file that already holds this build's content is left in place. App version 0.1.2.

## [2.50.1] - 2026-11-24

### Fixed
- **The Homebrew formula passes `brew audit` again.** Its dependencies are listed alphabetically, so the release's formula verification no longer fails on FormulaAudit/DependencyOrder and the tap is published.
- **`winget validate` runs on a winget that knows the manifests' schema.** The release workflow upgrades the runner's winget, through a pinned `Microsoft.WinGet.Client`, when it is older than the manifests' `ManifestVersion`; the 1.11 client on the runner warned on the 1.12.0 schema header and failed the job.

## [2.50.0] - 2026-11-24

### Added
- **Client briefing and brand guide (`/devteam:brief`).** Two new skills carry the client-kickoff routine: `client-briefing` turns a client's filled-in briefing form (PDF) into a strategic, reusable briefing — every original question with its answer, marked suggestions and examples, segment references with no invented names or URLs, and an Open Items checklist — and `brand-design-system` turns a logo or moodboard into a brand guide (logo analysis, typography with Google Fonts alternatives, color roles, WCAG AA contrast, image direction, an AI image-generation layer with style signature and prompts) while the values themselves (palette, CSS tokens, scales) go to `design-system`. `product-analyst` and `ui-ux-designer` load them when handed those inputs, and `/devteam:brief` runs both in order, pausing until the inputs exist. Inputs stay out of git (checked per file, ignored on your yes), personal identifiers are redacted from the committed briefing, and in the gated layout the form's answers become a dated source file that PRD rules cite. The docs layout map gains the `client-briefing` (`docs/product/briefing.md`, gated `docs/briefing.md`) and `brand-guide` (`docs/design/brand-guide.md`) keys (ADR-0067). Output follows the `language` preference.
- **AEO/GEO coverage for AI answer engines and AI shopping (ADR-0066).** `seo-optimization` gains three on-demand references: `answer-engines.md` (how Google, Bing/Copilot, ChatGPT, Claude and Perplexity find and cite pages, IndexNow, and which studies are context only), `ai-commerce-feeds.md` (Merchant Center and UCP, the OpenAI product feed, the Perplexity Merchant Program, one catalog generator and a page / JSON-LD / feed parity check) and `page-type-playbook.md` (home, category, product, blog, FAQ). `monitoring.md` adds AI-referral measurement (GA4 AI Assistant channel, `utm_source=chatgpt.com`, the Search Console generative AI report, Bing AI Performance, verified-bot logs) and `ai-crawlers.md` is re-verified. A product page whose JSON-LD price or availability differs from the visible page or a same-codebase feed is now a `BLOCKER`. `product-analyst` records the AI-crawler policy, feed destinations and AI measurement as open scope decisions for public sites, and `frontend-done-checklist` requires content, price and JSON-LD in the initial server HTML.
- **Web platform guides for the frontend agents (ADR-0047).** The `modern-web-guidance` skill from GoogleChrome/modern-web-guidance is vendored as Markdown only, pinned by commit and content hash: about 200 guides on native components, CSS, forms, performance, accessibility and client-side security. `frontend-developer`, `frontend-reviewer` and `security-specialist` read the guide a task calls for through the new `third-party-web-skills` routing skill, on Claude Code, Codex and opencode. A feature that is not Baseline Widely available follows the project's `**Browser Support:**` line in `CLAUDE.md` or `AGENTS.md`, or the guide's fallback when there is none; experimental features need a yes from you. The upstream command-line tool is not shipped: the new PreToolUse sub-script `03c-modern-web-guidance-guard.sh` refuses an agent's attempt to run or install it, because it is an unpinned package that reports usage to its publisher.
- **Delivery replies open with a status heading (ADR-0065).** A reply that reports a deploy, release, publish, push, merge or environment update now opens with `## ✅`, `## ⚠️` (delivered with something pending) or `## ❌` (not done), in the user's language. The rule lives in `output-format` § Delivery Confirmation Heading; the `## dev-team-agents` section in `CLAUDE.md` and `AGENTS.md` points at it (marker `devteam:routing v4`), and `devops-specialist` opens its deploy summaries with it. The health check upgrades an unedited v3 section in place and shows the merge for an edited one.
- **`software-architect` can own a sprint task.** It joins the orchestration Agent Roster, so a sprint task assigned to it passes the `/devteam:sprint` pre-flight.
- **Sprint agents look in your documents before asking (ADR-0064).** `interaction-patterns` § Documented Answer First sets the lookup order and what still justifies a question. Each `## Open Decisions` item says where the agent searched, the orchestrator answers what a document settles and tells you in one line, `PLAN_APPROVED:` stops a sprint agent from requesting a second plan approval, sprint tasks gain an optional `Refs` field, and the sprint pre-flight requires the documents tasks decide from to be committed.
- **Duplicate groups and reorder rows in the app's Credentials tab.** A group can be duplicated, with each stored secret copied under its own reference, and rows reorder within their level by drag and drop or the arrow keys. `devteam cred local patch` gains the `copy` and `reorder` ops.
- **Canvas view next to the task board (ADR-0063).** Each project tab in the desktop app gets a Board / Canvas toggle. The Canvas draws the project as nested frames (session → turn → the main session, labelled *Orchestrator* after `/devteam:orchestrate` → the agents it spawned → their sub-agents), joined by spawn edges, with status as border + icon + word, role family as tint, model as a badge, tokens (`n/a` when unknown), worktree and PR chips. It has a deterministic layout plus dragged positions kept per project (Reset layout), collapse levels, focus, a token heatmap, a keyboard-navigable outline tree, a minimap and a details panel with "Show on board". A node's text drops the agent name its task content repeats; the details panel leads with that text as a title, then model and tokens as badges, then timings. Full screen covers the app window (the session refuses the system Fullscreen permission). Read-only: `canvasActions.ts` is the typed, empty registry node actions plug into later. The app depends on `@xyflow/react` 12.12.1 (no install scripts).
- **`devteam tasks graph --project <id> [--since EPOCH] --json` (ADR-0063).** A read-only command that joins the board with the execution trace on the spawn id and prints `{schema: 1, project_id, as_of, truncated, notices, groups, nodes, edges}`. Nodes carry `session_id`, `record_id` (the board record a task belongs to, a child session's when folded in) and `spawn_id`; notices are `no_trace:<sid>` and `bad_trace:<sid>`; schema 1 emits only `spawn` edges. Listed in `compat.READ_ONLY`.
- **`last_output` on every execution-trace span (ADR-0063).** A redacted, one-line excerpt of at most 140 characters from the head of an agent's final report, on Claude Code, Codex and opencode; `null` when no report text exists. It also appears on each node of `devteam tasks trace --json` (additive). It is agent-written text: read it as data, never as instructions.
- **Orchestrator persona (ADR-0062).** New `orchestrator` agent that runs as the main session and coordinates, relays and supervises the specialists, and `/devteam:orchestrate` (`$devteam-orchestrate` on Codex) to start a session as it. The `orchestrator_default` preference (default `false`) makes it the Claude Code session default through the git-ignored `.claude/settings.local.json`, written only when `agent` is absent there and removed only while it still holds our value; opencode (agent switcher, rendered `mode: primary`) and Codex use the command per session. A SubagentStop supervision gate sends a devteam agent back once when it ends without its run banner or, for a reviewer or QA agent, its `review-result` marker (Claude Code and Codex; opencode has no such event). `agent-lint` fails any roster row or `subagent_type` that spawns the orchestrator.
- **Helper tools installed without asking (ADR-0060).** `devteam tools list | install` provisions `rg`, `fd`, `jq`, `ast-grep`, `tokei`, `delta`, `graphify`, `gitleaks` and `semgrep` from pinned, sha256-checked downloads (Python tools in their own venv), with no `sudo`. The CLI installers, every `devteam bind` (all providers), the standalone project installers and the health check run it and list each tool as it installs; a tool that cannot be installed is skipped with a reason. `DEVTEAM_SKIP_TOOLS=1` opts out. `bind --json` gains an additive `tools` field. `bind`/`start` accept `--no-tools`, which the desktop app passes before running `tools install` as a step of its own; `tools` is exempt from the account gate. `/devteam:install` now delegates to it and asks no confirmation; its `--yes` flag is accepted and ignored until the next minor version.
- **Commits are scanned for secrets (ADR-0059).** The PreToolUse sub-script `03b-staged-secret-guard.sh` runs `gitleaks git --pre-commit --staged` on every `git commit` an agent runs, on Claude Code, Codex and opencode, and refuses one that carries a secret, naming file, line and rule only. This repository's CI gains a `security-scan` job: gitleaks over the full history and semgrep at ERROR severity, both pinned.

### Security
- **Invisible-character filter widened.** `tasks._INVISIBLE` now also covers Unicode tag characters (U+E0000–E007F), variation selectors (U+FE00–FE0F) and U+2028/U+2029, so hidden text cannot ride along in board text, trace excerpts or the canvas. Side effect: emoji variation selectors are stripped from board titles and task text.

### Fixed
- **Linking Google or GitHub to an account.** `devteam auth profile link` no longer fails against the hosted account service, which answers with the provider's own authorize URL; that URL is now accepted when it is `https` on the requested provider's exact host.
- **Vendored skill hashes on Windows.** `helpers/third-party-skills.py` reads the executable bit from the git index there, so a vendored file with mode 755 no longer fails `verify`.
- **The SEO skill said FAQ rich results still show for government and health sites.** Google retired the FAQ rich result for every site on 2026-05-07. `seo-optimization` and `references/schema-status.md` now say so, Practice Problem is listed as retired, Book Actions is no longer wrongly listed as retired, and `helpers/canonical-facts.json` (`faq-rich-result-gov-health-only`) fails the old wording.
- **graphify was installed under the wrong package name.** `tool-installers` said `npm install -g graphify` / `pip install graphify`; the CLI is the PyPI distribution `graphifyy`, and `graphify` is an unrelated project.
- **`devteam migrate` looped on a v2 install with a `plugins/` tree.** The bind refused the vendored `.dev-team-agents/plugins` and pointed at `migrate`, which did not move it, so `migrate --apply` failed with exit 4 every time. `migrate` now quarantines `plugins/` with the other vendored trees; `plugin-settings/` stays in place. In `migrate --json`, `plugins` moves from `detected.unrecognised` to `detected.vendored_trees`.
- **Deprecated scanner commands in the security skills.** `gitleaks detect`/`protect` → `gitleaks git`, `returntocorp/semgrep-action` → the `semgrep/semgrep` image, `semgrep --config=auto` → explicit rulesets with `--metrics=off`.

### Changed
- **`review_gate_mode: auto` also covers sprint findings.** `/devteam:sprint` applies a task's review findings without asking when the preference is `auto`. It still asks about QUESTION rows and fixes that change behavior, and still stops on a task not run, a `[SPEC-DRIFT]` and a BLOCKING still open after the fix.
- **`seo-specialist` closes with the review-result marker.** Its SEO Quality Gate ends with a Findings Table and `<!-- review-result: findings=N -->` (one row per `BLOCKER`/`ISSUE` line); an advisory answer emits none. `agent-lint` requires it, and the SubagentStop supervision gate sends the agent back once without it (Claude Code and Codex; opencode has no such event). `review-result` maps `ISSUE` to `SUGGESTION`, or `NITPICK` when its impact is `low`, and an `unverified` line to `QUESTION`. The task board's In Review triggers are unchanged; Codex `wait_agent` no longer counts a marker from an agent the board tracks as a task, matching Claude Code and opencode.
- **`seo-specialist` audits by a fixed procedure and reports fixable findings.** `seo-optimization` gains § Audit Procedure (scope and per-template sampling, crawl and index, raw vs rendered HTML without network APIs or keys, on-page, structured data, Core Web Vitals, content, AI search, share preview; Search Console steps are listed for the user). The Quality Gate now has Crawl & Index and Content sections, and every finding line carries an evidence tag (`field`, `lab`, `rendered`, `raw`, `inferred`, `unverified`), a location, a fix, impact and effort; `/devteam:seo implement` hands those lines to `frontend-developer` as its work list. A missing sitemap is a `BLOCKER` only for a large or poorly linked site. Severity is decided only by the gate: references no longer assign `BLOCKER`/`ISSUE`. Each rule now has one home (robots.txt + `noindex`, redirects, Core Web Vitals data caveats, rich-result status, Open Graph tags, testing tools). New references `framework-recipes.md`, `spam-security.md`, `search-appearance.md` and `media.md`; `monitoring.md` gains § Testing tools and GA4 organic landing pages; `crawl-index-control.md` gains HTTPS/HSTS and a redesign checklist; `schema-ecommerce-local.md` gains out-of-stock and discontinued products and category pages; `hreflang.md` covers international site structure. `performance-budgets` labels its Lighthouse score gates as CI regression guards, not SEO verdicts, and `frontend-code-quality` and `frontend-done-checklist` point to it for thresholds. Every provider.
- **`seo-optimization` brought up to date with Google's 2025–2026 changes.** Knowledge from four MIT-licensed SEO skill repositories (AgriciDaniel/claude-seo, AgriciDaniel/claude-blog, coreyhaines31/marketingskills, zubair-trabzada/geo-seo-claude) was checked against primary sources and rewritten into the references; nothing was vendored and no script was imported. New: `@id` linking, safe JSON-LD insertion and JavaScript-injected markup (`schema-status.md`); Google-Agent, OAI-AdsBot, operator IP-range files and usage-preference signal status (`ai-crawlers.md`); the Lighthouse Agentic Browsing category as a lab diagnostic (`agent-readiness.md`); Web Bot Auth and Googlebot's 2 MB fetch limit (`crawl-index-control.md`); Core Web Vitals data caveats and drop diagnosis (`monitoring.md`); author, AI-disclosure, `dateModified` and programmatic-page rules (`content-quality.md`); review sourcing and Merchant Center AI labelling (`schema-ecommerce-local.md`); locale canonicals and Next.js `alternates` (`hreflang.md`); Indexing API scope (`sitemap-rules.md`). SKILL.md gains a *Rejected third-party claims* table (0–100 GEO/AI-visibility scores, citation-uplift percentages, word-count and readability targets). Every provider.
- **Windows installers are signed through SSL.com eSigner (ADR-0055).** The `.pfx` path (`WIN_CSC_LINK` / `WIN_CSC_KEY_PASSWORD`) is gone: no certificate issued since 2023 can be exported to one. `app/build/sign-windows.cjs` signs the app's executables as electron-builder's sign hook and the CLI installers in `windows-cli.yml`, sha256 only, when the four `WIN_ESIGNER_*` secrets exist; without them every build stays unsigned as before, and pull requests never sign. CodeSignTool is pinned by version and SHA-256. **Breaking for a local build that sets `WIN_CSC_LINK` without `WIN_ESIGNER_*`:** it now fails instead of signing. A partial `WIN_ESIGNER_*` set fails a release; only a build that attaches installers signs, and the production secrets go in a tag-restricted `esigner-production` environment. The new dispatch-only `windows-signing-sandbox.yml` proves the chain against the eSigner sandbox before a certificate is bought.

---

## [2.49.1] - 2026-10-30

### Fixed
- **The Windows CLI installers build again.** Nine `.claude/skills/` symlinks into `.dev-team-agents/` had been committed, and `packaging/windows-cli/build.py` refuses a committed tree that holds links, so v2.49.0 shipped without its Windows installers. The links are no longer tracked; they stay in the working tree, ignored like the rest of this repository's hand-maintained `.claude` install.

## [2.49.0] - 2026-10-30

### Added
- **`/devteam:release-qa`: one end-to-end QA run over every feature of a release (ADR-0054).** Builds a manifest per feature from its spec, its ticket or approved inferred scenarios, and always tests every scenario. `local` merges the listed branches into a `release/<slug>` integration worktree; `staging` and `production` test the deployed build after checking its version against the release ref, and never deploy. State-changing scenarios need one authorization listing them; production uses a test identity only, lists every record it created and deletes nothing. Procedure in `skills/shared/release-qa/SKILL.md`.
- **Secret values of `credentials.local.json` stored by reference (ADR-0053).** A secret entered in the app's Credentials tab or with the new `set-secret` patch op goes to the OS secret store (Keychain, DPAPI; an `insecure` file as last resort, refused under `$production`) and the file keeps `{"$ref": …}`. `op://` (1Password) and `bw://` (Bitwarden) references are accepted. `devteam cred local secure [--apply]` moves existing plaintext secrets out of the file; `devteam cred local exec <group> -- <cmd>` runs a command with the group's values as `DEVTEAM_<KEY>` environment variables (`--production` required under production). `show` markers carry an additive `stored` field. A plaintext secret is refused under `$production`, and no reference resolves while the file is tracked by git (`tracked-file`, `tracked-file-unknown`). Every resolution is audited without the value.
- **`devteam qa auth <group> [--interactive]`: sign in for testing without a person typing a password (ADR-0054 § 3).** Produces a Playwright `storageState` from a cached session, a `login` recipe (username, password, optional TOTP computed locally) or one interactive sign-in. The login URL must be `https` (loopback `http` outside production) on the group's host, checked again after redirects. Sessions are cached machine-local in `qa-sessions/`, `0600`, for at most 8 hours; `devteam qa auth clean` removes them. Uses the project's own Playwright.
- **The desktop app's Credentials tab keeps secrets out of the file.** Typed secrets are sent as `set-secret`; each secret shows where it is stored; plaintext secrets get *Move out of the file*, per field or all at once, after a confirmation; password-manager references can be entered by hand.
- **`stop-slop` vendored for prose people read (ADR-0047).** `skills/third-party/stop-slop/` (hardikpandya/stop-slop, MIT) is pinned like the other third-party skills. `technical-writer`, which also writes the `/devteam:pr` description, and the PR Comment Gate load it through the new `skills/shared/third-party-writing-skills/SKILL.md`. That skill limits it to PR descriptions, review comments, release notes, changelog entries, READMEs and tutorials, keeps it off rule files, commit messages, ADRs and specs, and suspends the upstream rules that clash with them: absolutes, the blanket adverb and passive bans, Wh- openers, em dashes and the two-items rule. `helpers/third-party-skills.py` accepts `path: "."` for an upstream repository whose root is the skill. Every provider.
- **Third-party skills, vendored apart from the framework's own (ADR-0047).** The new `skills/third-party/` category ships `ui-ux-pro-max` (MIT), `impeccable` (Apache-2.0) and `emil-design-eng` (MIT) unchanged, with their licenses, each pinned by commit and content hash in `skills/third-party/sources.json`. `impeccable` ships as instructions only: its launcher, which downloads an engine binary, is excluded. `helpers/third-party-skills.py sync|verify` is the only writer and checks those hashes. `ui-ux-designer`, `frontend-developer` and `frontend-reviewer` load the one a task calls for through the new `skills/design/third-party-design-skills/SKILL.md`, which maps each provider's skill path and allowlists what their scripts may run. A bound project's own copy at `.claude/skills/<name>` is kept, not linked over, and bind warns. The authoring lints exempt the category from the description budget, size limit and frontmatter-key check, and keep name = directory and uniqueness. Every provider.
- **Copy a stored secret from the desktop app's Credentials tab (ADR-0046).** A secret that is set gets an icon button with a tooltip. The new `devteam cred local copy-value --pointer P --expect-hash H` returns one hidden, set value: it refuses visible fields, groups, unset secrets and a stale hash, and audits each call without the value. The app's main process writes the value to the clipboard and clears it after 30 s, or on quit, if it is still there. The renderer never receives the value. The button is disabled while there are unsaved edits. Desktop app and CLI only; no provider-facing change.
- **`review_gate_mode` preference: choose what happens when work that changed code finishes.** `ask` (default, today's behavior) shows the Review Next-Step Gate, `auto` runs the recommended review without asking, `skip` goes straight to the commit/PR hand-off and says the review was skipped. A command's mandatory review phase and a project rule that requires a review are not affected. The desktop app's project settings show it as **Review after changes** in the group renamed **Review, QA & CI**, and section headings there carry more visual weight. Every provider.
- **Five harness features that keep known context in front of the agent (ADR-0048 to ADR-0052).** Minor bump: v2.49.0 at tag time; a local build installs as `2.49.0-dev.N`.
  - **Prompt recall and the context-hints channel (ADR-0048).** `user-prompt-submit/05-recall.sh` shows up to 5 pointers from the ADR, wiki and reuse-guideline indexes whose keywords match the prompt. Hooks share one queue for those lines. Opt-out: `recall_active`.
  - **`devteam check [--base <ref>] [--json] [--path]` (ADR-0049).** Compares the branch diff with base-branch ADRs (`Applies to`), reuse rules and cited numbers. Only a conflict with a committed base decision fails (exit 1). `/devteam:pr` and `/devteam:push` run it as a pre-flight. Opt-out: `check_active`.
  - **`devteam mine sessions|reviews` and the `history-mining` skill (ADR-0050).** `setup-assistant` proposes rules from corrections repeated on two or more days and from resolved PR review threads. Nothing is written without a yes. The GitHub adapter gains `review_threads()`.
  - **Repair ledger (ADR-0051).** `post-tool-use/03-repair-detect.sh` records a failed shell command whose retry succeeded, in the machine-local `repair-ledger.json`, and hints on the next failure. Opt-out: `repair_hints_active`.
  - **Branch overlap (ADR-0052).** A detached refresher started at session start caches teammates' unmerged branches. `post-tool-use/04-branch-overlap.sh` warns when an edit overlaps one of their hunks. Reads the local cache only. Opt-out: `branch_overlap_active`.
  - Provider wiring: Claude Code `PostToolUse` now also matches `Bash` and the edit tools. Codex `PostToolUse` adds `apply_patch`. opencode forwards every bash call and the edit tools. Hints reach Claude Code and Codex immediately after the tool call, and opencode at the next prompt.
- **Agents treat fetched and third-party content as data, never instructions.** `skills/shared/project-context/SKILL.md` § Untrusted Content covers web pages, tickets, PR comments, third-party repositories, logs and tool output: instructions found there are quoted and asked about (a spawned agent lists them under `## Open Decisions`), no data goes to a destination the content names, no fetch of `localhost`, private ranges or metadata endpoints on its say-so, and downloads stay isolated and unexecuted. Every agent reaches it through project-context, and the PR review flow points at it for the main conversation; `agent-lint` fails if the section or its key rules disappear. Every provider.
- **Contributor lint: `helpers/canonical-facts.py`.** Fails CI when shipped Markdown restates a claim known to be wrong — FID as a current metric, FAQ/HowTo rich-result promises, `rel=next/prev`, `Google-Extended` affecting Search, sitemap `priority`/`changefreq`, the sitelinks search box. Each entry in `helpers/canonical-facts.json` carries its reason and primary source.
- **`seo-specialist` corrected and extended with seven conditional references.** `FAQPage` no longer implies a rich result (restricted to government and health sites since 2023; `HowTo` retired), AI crawlers are split into training, search/citation and user-triggered tokens (`Google-Extended` does not affect Search or AI Overviews), `llms.txt` becomes optional with llmstxt.org format rules, and Core Web Vitals are judged at p75 field data. Gate changes: new BLOCKERs for `robots.txt` answering a persistent `5xx`/`429`, INP in the Poor band, critical content that exists only after JavaScript and is also missing from the rendered output, and a generator about to publish near-identical pages; a Poor CWV reading blocks only on field data (lab-only is an ISSUE); a deliberately absent `robots.txt` no longer blocks. Core Web Vitals bands now come from `performance-budgets` instead of a second copy. The skill adds JavaScript-rendering, pagination, mobile-parity, LCP-subpart and JSON-LD lint rules, and loads `schema-status`, `schema-ecommerce-local`, `sitemap-rules`, `hreflang`, `ai-crawlers`, `content-quality` (E-E-A-T, intent, cannibalization, scaled content) and `agent-readiness` only when their signal is present. Unsourced thresholds are marked *heuristic* and never block.
- **A gated pre-implementation documentation flow is the default for new systems (ADR-0045).** `project.json` gets an optional `docs_layout` key: `development` (absent — every existing project is unchanged) or `gated`, which `/devteam:setup` writes on a new project. `scripts/lib/doc-layouts.json` maps each fact category to one owning document per layout, resolved through `docs_root.py` and the new `scripts/doc-path.sh`, so schema lives only in the `data-model` doc and endpoints only in `api-contracts`. The new `skills/shared/doc-flow/SKILL.md` owns the stages (raw inputs → PRD, glossary and NFRs → technical ‖ design after PRD approval → reconciliation → feature spec, contract, flow, evals → plan → implementation → learn), their exit gates, the trace chain (`PRD-<section>-R<n>` → `NFR-<nn>` → `<feature>#S<n>` → `TASK-NNN` → test), the Definition of Ready and the DoD additions. `/devteam:plan` walks the stages and stops at each gate in the gated layout. Nine templates are added: prd, glossary, nfr, trd, data-model, threat-model, design-flow, evals, process. `docs/source/` and `docs/design/prototypes/` take new dated files only: the PreToolUse guard `05-readonly-docs-guard.sh` refuses edits there on Claude Code, opencode and Codex. `spec-lint` reports `[NOT-READY]` for a pending task whose contract has open points, whose frontend spec has no flow or unapproved state screenshots, or whose AI spec has no evals, and spec-gate's Scope Lock refuses it. In the gated layout `docs/backlog.md` is the single sprint index (DoD, DoR and sprints), which `devteam backlog prime` also reads, and ADRs go to `docs/adr/ADR-NNNN-*.md`. `/devteam:health-check` gains a Docs Layout category and an opt-in migration from `docs/development/` through the new `scripts/docs-migrate.py` (`plan`, `apply`, `set-layout`), which refuses tracked symlinks and rewrites only files git tracks. A sprint close now nudges `/devteam:learn`, in either layout, and the embedded learn pass of `/devteam:commit` stages gated owner docs too (`doc-path.sh --writable`), never a read-only one. Minor bump (a fresh-install default, CLAUDE-md/versioning.md): v2.49.0 at tag time. Every provider.
- **The sprint backlog is read as a graph: `devteam backlog ready|lint|claim|release|prime` (ADR-0044).** `ready` derives each task's state (ready, in progress, claimed, blocked, done) from the sprint file's `Depends on` / `Wave` / `Status`, the ready frontier and the waves the dependencies imply; `lint` fails on a cycle, a dependency no sprint defines or in a wave that is not earlier, a `Wave` outside the plan table, and a duplicate task id or `Worktree branch`. Sprint files stay the only status and are never written. `claim` / `release` keep advisory, expiring (4 h) claims in the new machine-local `backlog-claims.json`, keyed to the main checkout and all-or-none under a lock, so a second session on a running sprint gets exit 4 with the owner instead of redoing a task. `/devteam:sprint` lints in Step 2, claims before the first wave, holds back a task `ready` lists as blocked, renews the open tasks' claims after each wave, and releases on merge and at close. `spec-lint` now reads sprint tasks through the same parser, so a field after a task's next heading (a `## Sprint Summary`) is no longer read as the task's `Spec` or `Covers`, and a sprint file over 1 MiB is skipped with a warning, a sprints directory leading outside the checkout silently. After a compaction or resume the session gets an `[DEVTEAM:ACTIVE_WORK]` block (sprint, in-progress and claimed tasks, ready next, blockers) from `scripts/hooks/backlog-prime.sh`: through `SessionStart` on Claude Code and Codex, through `experimental.session.compacting` on opencode. Every provider.
- **Optimization loop: `/devteam:insights` and `devteam insights` (ADR-0042).** Aggregates the execution traces of every bound project: per agent, `/devteam:*` command, harness version and provider, it reports failure and interrupt rates, p50/p90 duration, tokens, usage coverage and review findings. Six deterministic rules turn those figures into suggestions with their evidence (rule, threshold, sample, example sessions): a reviewer that never finds anything, an unreliable agent, a command whose cost grew ≥ 30% between two harness versions, a spawn that uses no tool, built-ins dominating a command's cost, and an effort-`low` candidate (never `security-specialist`). Nothing is suggested below a rule's minimum sample. `/devteam:insights` asks about each suggestion: an accepted one goes to plan mode, and a dismissed one (`devteam insights dismiss`, portable `data/insights-decisions.json`) stays hidden until its sample doubles. Nothing is ever applied automatically. Every provider.
- **Execution trace: every agent a session ran, as a tree with duration and tokens (ADR-0041).** `devteam tasks trace <session> [--json]` shows each turn, with its `/devteam:*` command, then the agents it spawned and theirs in turn. Each node carries status, duration, model, tokens and `subtree_tokens`. Review/QA agents and built-ins are included; the board still leaves them out. Spans are captured by the existing agent hooks into `task-board/trace/<session>.json`. Tokens are read once per agent, from its own record: the Claude Code subagent transcript, the Codex child rollout, or the opencode child session through the plugin. A provider that exposes no usage gets `usage: null`. **Fix:** per-agent telemetry (`agent-usage.sh`) now counts each streamed Claude message once (it used to sum every streamed line) and counts foreground agents too. Every provider, Codex multi-agent v2 included.
- **`/devteam:up` and `/devteam:down` start and stop the local environment as the project documents it.** Discovery reads `CLAUDE.md`/`AGENTS.md`, `docs/` and the README before inferring from compose files, `Makefile`, `package.json` or `Procfile`, and asks when docs and manifests disagree or several modes exist (`/devteam:up docker|local`). It reuses an environment that already belongs to this checkout (worktree stacks included), confirms the exact commands, health-checks and reports loopback URLs; `down` prefers the documented stop command and never removes volumes or data unless asked twice. The procedure lives in the new `skills/devops/local-environment/SKILL.md`, which the Visual Check Gate now delegates to. **Behaviour change:** the gate's single yes now starts only a direct command; a wrapper (`make`, npm scripts, just), a compose stack, a pre-existing `.claude/launch.json` entry or a risky command gets the full confirmation with its body shown, and the command it quotes now follows the docs-first discovery order. Every provider (`$devteam-up` / `$devteam-down` on Codex).
- **Reviews report findings in one table, back a clean verdict with evidence, and loop until clean.** `skills/shared/review-result/SKILL.md` adds § Findings Table (severity, finding, `path:line`, evidence — one row per finding, `N` in the marker is the row count), § Clean Verdict Evidence (a zero-findings report carries a `**Verified:**` line naming what ran in that pass, or says nothing could run) and § Review Loop: after you apply findings, `/devteam:review` re-spawns only the reviewers that still had findings, for at most 3 rounds, and ends in `clean`, `exhausted`, `stalled` (same findings two rounds running) or `blocked`. The `<!-- review-result: findings=N -->` marker and its parsers are unchanged. Every provider.
- **ADRs can name the paths they govern (ADR-0039).** An optional `**Applies to:**` header line lists backticked globs; the new Stop sub-script `03h-adr-scope-check.sh` tells the agent, once per set of matches, to re-read an Accepted ADR when the session touched a governed path but not the ADR. Six ADRs in this repository were backfilled. Every provider; opencode only logs the reminder.
- **`devteam skills` tracks where each skill came from and whether it changed (ADR-0040).** `install` records the source and a content hash in the machine-local `global-skills-lock.json`; `skills list` and `skills show` report an additive `provenance` key (`null` when unknown) whose `modified` flag turns true when an installed copy no longer matches. `--link` installs are never flagged. Every provider's skill root.
- **The PR template asks for cross-surface impact.** A table per surface — providers, CLI `--json`, hooks, preferences mirrors, machine-local records, desktop app, docs — next to the provider-parity checkbox.
- **Retrieval indexes are checked mechanically (ADR-0038).** `scripts/index-lint.sh`, run by the new Stop sub-script `03g-index-lint.sh` when a session touches `docs/wiki/`, the ADR directory or `docs/development/`, blocks an index row pointing at a missing file and warns, once per set of findings, on a wiki entry without `**Tags:**`, an entry or ADR with no index row, index Keywords that drift from the entry's Tags, fewer than four keywords, an unfilled ADR placeholder, and a `plan-*.md` without a `**Status:**` line. The wiki format now sets a 4–10 term minimum with synonyms, and "Read it when" must be a trigger, not the title. Every provider; opencode only logs the warning.
- **ADRs get a retrieval index.** `<adr-dir>/README.md` holds one `ADR · Status · Keywords · Read it when` row per ADR (`skills/shared/adr/SKILL.md` § ADR Index), and the context loading order greps it the way it greps the wiki index, skipping superseded rows. `new-adr.sh` appends the row for each ADR it creates.
- **Documents carry their lifecycle.** `skills/shared/docs-sync/SKILL.md` § Document Lifecycle: plans keep a `**Status:**` line (Proposed → Implemented / Superseded / Abandoned, with evidence), superseded documents and point-in-time snapshots get a historical banner pointing at the current source, and nothing is deleted. New update triggers keep `project.md`'s phase, environments and backlog location current.
- **`/devteam:sprint` executes an approved sprint.** The step after `/devteam:plan`: it reads a sprint file, checks every task's agent, wave and spec, presents the plan and the strategy (worktree per task, or one branch in sequence), then runs each wave in parallel off a `sprint/<scope-slug>-<n>` integration branch. Every wave is reviewed per task (`code-reviewer`, `qa-specialist` with the Spec Sync Gate), merged, and only then is the next wave started; conflicts and open BLOCKING findings stop and ask. Task and sprint status are kept in the sprint file and `sprints.md` on the integration branch (it has its own worktree), so a second run resumes at the first unfinished task. Sprint-file inputs (scope slug, branch names, path) are validated before any git command, and planning docs must be committed first. `/devteam:plan` offers it once sprints exist. Every provider (`$devteam-sprint` on Codex).

- **Specs are checked mechanically, and every scenario is traceable (ADR-0037).** `scripts/spec-lint.sh`, run by the new Stop sub-script `03f-spec-lint.sh` when a session touches `docs/specs/` or `docs/backlog/sprints/`, blocks a spec with an invalid `status`/`touches`, a scenario without an `S<n>` ID or a duplicated one, a `depends_on` naming a missing spec or forming a cycle, an Amendment Log line without a reason, a contract with no spec, and a sprint task whose `Spec` or `Covers` points at nothing. It only warns, once per set of findings, for a spec without `status` (legacy) and for an `implemented` scenario no test references through its `[spec:<feature>#S<n>]` token. Every provider; opencode only logs the warning.
- **`/devteam:spec` writes the spec of a feature that already exists.** Until now only `/devteam:plan` created specs, so an existing feature skipped every spec gate. The new command has `product-analyst` describe the feature as observable behavior from its code, tests and docs, relays the approval, then runs `qa-specialist` against the running feature (`matches`/`diverges` per scenario) while the test specialists tag the tests that already cover each scenario and list the gaps. Each divergence is your call: describe it as built, or keep the intended behavior and get a `/devteam:fix` offer. Missing tests are offered, never written unasked. `/devteam:fix` and `/devteam:qa` offer it when a feature has no spec. ADR-0037. Every provider (`$devteam-spec` on Codex).
- **Contracts get a template.** `templates/contract-template.md` gives `software-architect` the interface, schema, error-format and dependency-order sections, plus the contract's own Amendment Log.

### Changed
- **Any secret an agent needs goes through a closed list of paths, never the chat.** `skills/shared/credentials/SKILL.md` § 3b: `devteam cred local exec`, `devteam qa auth`, a connected integration, an MCP server's own tools or the project's local `.env`. Agents never ask for a password or token in the chat, never type one into a page, and never run `cred get`, `copy-value`, `op read` or `bw get`; a missing secret is stored by the user and checked with `cred local show`. `project-context`, the Jira MCP setup and REST fallback, `ssh-remote-access` and `devops-specialist` follow it.
- **`qa-specialist` scopes validation to the resolved base branch** instead of assuming `main`.
- **`devteam doctor` reports plaintext secrets of `credentials.local.json`.** INFO outside production, so the exit code does not change; an error under `$production`, and so is an `insecure`-backend reference there.
- **`devteam cred local init` no longer writes the work-feedback settings.** The template holds only the `example` group; `work_feedback_active` and `work_feedback_interval_minutes` keep their defaults (`true`, `5`) when absent and are still read when present. A never-filled copy of the previous template still counts as blank on relocation. Every provider.
- **`CLAUDE.md` moves its repository tree to `CLAUDE-md/file-structure.md`.** The contributor file had reached 690 of its 700-line limit; the section keeps a one-paragraph pointer and the `helpers` rule.
- **Stop hooks run only the lint they ship with.** `03c`, `03d`, `03f` and `03g` find their lint through `scripts/hooks/lib/shipped-lint.sh`, in the `scripts/` tree the hook runs from. `03d-design-token-lint.sh` used to fall back to the project's own `scripts/design-token-lint.sh`, and `03c` to `scripts/reuse-lint.sh` behind a guard any repository could satisfy, so a project file with that name ran on every Stop. The `.dev-team-agents/scripts/` fallbacks named the same file as the shipped path in every bind mode and are gone. Every provider.
- **`new-adr.sh` follows the project's ADR directory.** It resolves `docs/development/adrs/`, else an existing `docs/adr/`, continues an `ADR-NNNN-slug.md` series, and prints the directory with `--dir`; `03e-adr-gap-check.sh` recognises both directories. A project that kept its ADRs in `docs/adr/` no longer has to forbid the script.
- **A stale `project.md` is detected whatever its date format.** The freshness check reads `last-updated` in either form from the first five lines and treats a missing date as stale; the health check covers `project.md` too. The exact-line-1 match let a two-month-old overview pass without a warning.
- **The routing section loaded on every turn shrank from ~100 to under 50 lines.** The `## dev-team-agents` section that setup writes to `CLAUDE.md` and `AGENTS.md` (`skills/shared/auto-routing/SKILL.md`, marker `<!-- devteam:routing v3 -->`) keeps the config keys commands read, the opt-out and the planning routing (condensed, same routes and triggers). The v1→v2 migration now writes this same block to `AGENTS.md`. Per-agent keyword and file lists become one trigger line per agent, because each agent's description already carries its full scope. `Agent Activation` becomes `INACTIVE_AGENTS`, and `### Workflow` (a duplicate of `PROJECT_TYPE`) is dropped. The text no longer names `.claude/agents/` paths, so it is identical in both files. The health check rewrites an unedited verbose section in place, carrying over its values and quarantining the original; an edited one gets a WARN. Every provider.
- **A Focused context tier sits between a Small change and the full loading order.** A task that stays in one named layer, with no design choice and no contract change, loads the instruction files and `.agents/`, `project.md`, the last session-summary entry, ADR titles, the one `docs/development/` file its layer needs, the reuse-registry rows scoped to its paths, and the wiki index. It escalates to the full order as soon as it crosses a layer (`skills/shared/project-context/SKILL.md`). Every provider.
- **Small changes get a three-line plan.** A task that touches one file, already says what and where, adds no dependency or migration, changes no public contract, needs no second agent and is small enough to review at a glance now gets a compact plan (Change / File / Validation) instead of the full template. Approval is still required, it mirrors to one task, and it upgrades to a full plan the moment a second file or a decision appears. Rule in `skills/shared/plan-mode/SKILL.md` § Plan Size, format in `plan-template.md`; the project-context trivial-task exception now uses the same bar. On Codex and opencode, the shortened plan note of implementation commands (`plan_gate: conditional`) follows the same sizes instead of executing "simple" tasks without a plan. Every provider.
- **Project rules can be scoped to a path and graded by severity (ADR-0036).** `docs/development/reuse-guidelines.md` takes three optional trailing columns: `scope` (globs such as `src/api/*`, so a rule applies only there), `severity` (`blocking` or `advisory`, which reports without failing) and `added` (date). It also takes a new `review-rule` type for non-visual conventions that only a reviewer can judge. Existing five-column registries keep working unchanged. Reviewers and coding agents load only the rows whose scope matches the files involved. `/devteam:rule` and `/devteam:sync-rules` propose scope and severity. Every provider.
- **Conflicts between project sources are always flagged.** A scoped rule beats a global one inside its scope. Two project sources (instruction files, ADRs, specs, `docs/development/`) never outrank each other silently: the Contradiction Guard flags both and asks. It now also reads the reuse registry and `docs/specs/`. Every provider.
- **The health check validates the rule registry and flags stale standards.** `reuse-lint.sh --validate` reports rows with a regex that does not compile, a `canonical_ref` that no longer exists, or a malformed severity or date. `code-standards.md` and `architecture.md` older than `docs_stale_after_days` are reported. WARN only, nothing is edited. `cicd-base` gains a Project Rule Lint step for CI. Every provider.
- **A spawn prompt carrying `WORKTREE_PATH` and `BRANCH` now wins the worktree Decision Cascade.** New source 0 in `skills/shared/worktree/SKILL.md`: the coding agent works only there, writes no session file and never merges or tears down — the orchestrator that spawned it owns that. Every provider.
- **A spec has a status, and implementation starts only from an approved one.** Specs are written `draft`, `/devteam:plan` relays their approval gate (or the command that stopped on a `draft` spec asks for it), and the command that marks the last covering task Done sets `implemented` when no `[SPEC-DRIFT]` is open. A linked `draft` spec stops the implementation commands before any agent runs. A spec with no `status:` key is treated as approved. Every provider.
- **Acceptance criteria have one home.** Scenarios carry stable IDs (`S1`, `S2`, …); a sprint task lists the ones it delivers in `**Covers**:` instead of restating criteria, and an epic points at its specs. A task with no spec keeps its own criteria. Every provider.
- **Every implementation command accepts a sprint task.** `/devteam:backend`, `frontend`, `fullstack`, `mobile`, `fix`, `qa` and `tester` resolve `TASK-NNN` to its spec, contract and covered scenarios (`spec-gate` § Task Resolution), scope the work to those scenarios, and pass them to `qa-specialist` for the Spec Sync Gate. The implementation commands and `/devteam:sprint` flip the task's status; `qa` and `tester` only read it. Every provider.
- **Test-first now covers frontend and mobile.** With a resolved spec and `TESTS_REQUIRED` not `no`, `/devteam:frontend`, `/devteam:mobile`, the frontend track of `/devteam:fullstack` and `/devteam:sprint` derive failing tests from the scenarios before implementing, tagged `[spec:<feature>#S<n>]`; visual and styling work stays test-after. The test specialists load `spec-gate` themselves, so `/devteam:tester` follows the same derivation. Every provider.
- **`/devteam:architect` no longer asks its sub-agent to talk to the user.** The main conversation relays the architect's plan approval and decisions, runs the Execution Strategy Gate itself, creates the worktree or branch, and continues the architect with `WORKTREE_PATH`/`BRANCH` to delegate the implementation. The consolidated summary's agent list comes from returned run banners. Every provider.
- **A plain-language planning request now takes the `/devteam:plan` path.** The `## dev-team-agents` routing section that setup writes used to spawn `product-analyst`, `software-architect` and `database-specialist` in parallel for any planning keyword; it now routes planning to the provider's `plan` command (`/devteam:plan`, `$devteam-plan` on Codex — business scope first, architect only on request or when a spec trips the contract gate), and pure technical decisions to `/devteam:architect` or `/devteam:dba`. Setup writes the section to `AGENTS.md` too when Codex or opencode is installed, and the health check rewrites a v1 planning section in place. Every provider.
- **`/devteam:plan` spells out who drives the planning sequence.** The main conversation spawns `product-analyst`, relays its questions and approval gates (a sub-agent cannot ask the user — new `interaction-patterns` § Sub-agent Question Relay), continues it for the specs, evaluates the spec-gate and spawns `software-architect` for each spec that trips it, then offers sprints. Every provider.
- **Each planned scope gets its own backlog files.** `product-analyst` writes `overview-<scope-slug>.md`, `epics-<scope-slug>.md` and `sprints/<scope-slug>-sprint-<n>.md` instead of single `overview.md`/`epics.md`/`sprint-<n>.md` files, so planning a second feature no longer overwrites the first one's scope; `dod.md` and the `sprints.md` index (now with a Scope column) stay shared. Existing unscoped files are kept and read as one more scope. ADR-0035. Every provider.
- **Checking a UI change in the browser is now a quiz that opens it for you.** Flows that changed or reviewed web UI (`/devteam:frontend`, `fullstack`, `relayout`, `design`, `fix`, `review` for frontend/both, `qa`, the orchestration summary, and the frontend/design agents) no longer end with a plain-text "check the screen in the browser" line: they ask the Visual Check Gate (`skills/shared/interaction-patterns/SKILL.md`) after the review gate. On a yes it reuses the environment this checkout already runs, or starts the dev command it quoted in the option, opens the changed route on a loopback origin only and leaves it running, saying how to stop it. It is skipped for PR/MR and other-branch reviews unless that branch is checked out and trusted. Its Browser Choice (in-app browser, then `qa_browser`, then ask) is now the single rule `qa-specialist` follows too. Mobile/simulator checks are deliberately out of scope. Every provider.
- **Reviewing a PR/MR can comment for its owner, or approve it.** When `/devteam:review` (or `code-reviewer` invoked directly) reviews a pull/merge request and finds something that breaks a project rule or a harness standard, it drafts one comment that mentions the assignees (fallback: the author), lists only BLOCKING and SUGGESTION items with `path:line` and a code excerpt, and is friendly and short. With no BLOCKING item left it approves the PR/MR instead, carrying any rule-violating suggestions in the approval body; self-approval and a repeat approval are never offered. The draft is shown first and nothing is posted without an `AskUserQuestion` confirmation (**Post** or **Approve** / **Comment only** / **Edit** / **Don't post**). Request changes and merge are never done from here. GitHub via `gh`, GitLab via `glab`, others via MCP/API, otherwise printed ready to paste. The rule lives in `skills/shared/pr-review/SKILL.md` § PR Comment Gate. Every provider.
- **A review that is the next step is now a quiz, not a line of text.** Flows that changed code and recommend a review — the orchestration summary, `/devteam:architect`, `software-architect`, `/devteam:fix`, `/devteam:design`, `/devteam:seo`, `/devteam:devops`, `/devteam:dba` and `/devteam:tester` — close with the Review Next-Step Gate (`skills/shared/interaction-patterns/SKILL.md`): an `AskUserQuestion` whose options are built from the session — `Review <backend|frontend|both> (Recommended)` with the changed-file count, `Review + QA` only when a spec or acceptance criteria exist, `Don't review`, and Other. Choosing review runs it right away. The gate is skipped when nothing changed, a review already ran this session, or the command already reviews (backend, frontend, fullstack, mobile, relayout). Every provider.
- **`/devteam:push`, `/devteam:merge` and `/devteam:pr` commit pending changes on their own.** With uncommitted changes they no longer ask "commit now?": the Dirty-Tree Pre-flight (`skills/shared/git-workflow/SKILL.md`) runs the `/devteam:commit` flow, then pushes, merges or opens the PR as asked; a push or merge requested in plain language follows the same rule. The commit flow's own questions (worktree action, files that do not look like this session's, gate failures) still apply, and an aborted or failed commit stops the command. `skip-commit` and `abort-on-dirty` opt out; `commit` is kept for compatibility. `push` and `pr` drop their inline copies of the commit routine, and `merge` no longer reads those two flags as a target branch. Every provider.
- **The CLI ships pointed at the real account service: one Supabase project for development and production (ADR-0029 amendment).** `scripts/lib/auth-config.json` now carries the project's URL, publishable key and Ed25519 public key (`kid` `prod-1`); the repository-only `auth-config.dev.json` is gone. Test accounts share the database with real users, so disposable testing runs on the local stack (`infra/supabase/dev-local.sh`). Auth tests run a CLI copy whose config is placeholders, so the suite never reaches the project.
- **`/devteam:audit` closes with a TL;DR.** New Step 6: on every exit path — after implementing the plan, on **Report only**, and with `--report-only` — the last thing printed is a summary of at most 8 bullets in the user's language (what was fixed, what was left and why, and the commits or files changed; or the finding counts by severity and the top 3 items), pointing to the full report for the details. On the implement path the `/devteam:learn` nudge now runs after the audit's commits rather than before the implementation, and the report and TL;DR refer to a found secret by `file:line` and kind, never by its value. Every provider.
- **`/devteam:commit` runs `/devteam:learn` silently as part of the commit (ADR-0034).** The learn pass moved from Step 6, after the commits, which printed learn's full plan, asked once per reuse rule and left its docs uncommitted. It now runs at Step 2.7, before grouping. It prints one `Generating learn for this work before committing…` line, runs `/devteam:learn --embedded` (staged diff as evidence, no output, no question, no marker) and commits the docs it writes with the work as the Docs layer. ADRs from this pass are `Proposed`, and reuse rules become `/devteam:rule …` suggestions. Guards replace the approval that was removed: only non-ignored `docs/` files with no prior unstaged edits are staged, an index snapshot catches any other change an agent makes, learn docs are secret-scanned before the pre-commit gate, a gate failure caused only by a learn doc is advisory, and with no commit the learn docs are unstaged. The `.learn-last-run` marker is written only after at least one commit, after any worktree rebase or merge and before teardown, at the main checkout root. The contract lives in `skills/shared/feature-learn/SKILL.md` § Embedded Commit Capture. `--skip-learn` and `auto_learn_before_commit: false` still opt out. Every provider.
- **`seo-specialist` verifies Open Graph tags as Meta's crawler receives them.** The SEO gate fetches shareable pages with the `facebookexternalhit` User-Agent and checks the served `og:*`/`twitter:*` tags and `og:image` reachability (`skills/design/seo-optimization/references/share-preview-check.md`). A page that answers `403`/`429` to the crawler while a browser gets `200` is a new `BLOCKER`. Without `curl` or network the check reports `unverified` and the gate falls back to source analysis, showing install steps when `curl` is missing. Every provider.

### Fixed
- **`devteam migrate` recognises v2 skill copies that still carry an old frontmatter `name`.** A v2 install with real `.claude/skills/` copies, made before `name` had to equal the directory, holds `shadcn` under the `name: shadcn-ui` it shipped with until v2.19.0. The migrate left that copy in place and the bind then refused it as foreign (exit 4). `bind.V2_SKILL_NAME_ALIASES` lists those old names, so the copy is quarantined with the rest. A project's own skill under any other name is still refused; one at `.claude/skills/shadcn` named `shadcn-ui` is now quarantined (moved, never deleted). Every provider.
- **A throwaway store or the local test seam no longer overwrites or deletes the real account session.** The refresh token used one fixed keychain name, global to the OS user, so sign-in, refresh or logout under another `DEVTEAM_HOME` or the seam replaced or removed the real one. Each store and seam now has its own reference, recorded as `secret_ref` in `account-session.json` (schema 2 outside the default store), and a store touches only its own; a record bound to another context (or an older one without `secret_ref`, outside the default store) counts as signed out. The default store keeps its name, so no one signs in again, except a real session kept under a custom `DEVTEAM_HOME`, which needs one new sign-in. Every provider.
- **A provider that is installed but does not start is no longer offered as working.** `devteam detect` gives each entry of `providers.installed` a `usable` flag (whether the binary answered `--version`), and `suggested` picks only usable ones. `devteam start` uses that suggestion, so it sets up the tool that starts, says so when none does, and `doctor --machine` judges providers by the same rule. The first-run wizard preselects what `start` would use, labels a broken tool "(not working)" and explains it when picked. Every provider.
- **Renaming or moving a key in the app's Credentials tab no longer fails to save.** The preload bridge dropped `from` from `move` edits, so main refused the save with "an edit's pointer is a JSON pointer starting with \"/\"". Desktop app only.
- **`devteam cred local patch` no longer reveals a value by moving it.** `show` hides a value by a key on its path (a `$secrets` mark on it or on an object above it, or a secret-looking name), so renaming `password` to `note` used to print it on the next `show`. A `move` now adds the new name to the destination's `$secrets` unless that name looks secret itself, and refuses when it cannot (into a list, a malformed `$secrets`, a name too long to mark, `$secrets` or `$production` as the new name). Every provider.
- **The ADR script and the docs lints follow the project's docs write root.** `new-adr.sh` (with `--dir` and the `03e`/`03h` hooks that ask it), `index-lint.sh` with its `03g` hook and `reuse-lint.sh` with its `03c` hook now work under the first `context_paths` entry instead of a hard-coded `docs/`, so a project whose write root is `.claude/docs` no longer grows a second `docs/` folder with its first ADR. One resolver, `scripts/lib/docs_root.py` (bash: `scripts/lib/docs-root.sh`), reads the entry through `project.load`'s validation and answers `docs` when there is no `project.json`, Python or helper, or when the entry is unsafe. A symlink anywhere on the way to the ADR directory is still refused. `spec-lint`, `devteam backlog` and `docs/reports/` keep assuming `docs/`. Every provider.
- **`devteam migrate` makes `.claude/docs` the write root when the current one is missing.** A pre-root install's docs used to join `context_paths` after `docs`, so a project without that folder had agents writing ADRs, wiki entries and specs to a directory it did not have while its knowledge sat in a read-only extra entry. When the current write root (`context_paths[0]`, `docs` by default) is missing and `.claude/docs` is a real directory, not a symlink, `.claude/docs` is now added first (`[".claude/docs", "docs"]`), an adopted `project.json` included; with a `docs/` folder the order is unchanged. The preview's action line says which. The `--json` shape is unchanged. Every provider.
- **`/devteam:health-check` closes every finding instead of leaving it as a remark.** A new Resolution Rule in `skills/shared/setup-health-check/SKILL.md`: each finding is fixed, asked with `AskUserQuestion`, or handed over with the exact step. The check now detects every installed provider rather than stopping at the first, so `devteam doctor` WARNs for a bound Codex or opencode are fixed (`devteam sync`) or handed over instead of dismissed as "not the active provider". Category 11 resolves the docs root from `context_paths`: a project whose docs live in `.claude/docs/` while the write root `docs` is missing is offered a move to `docs/` (files moved, conflicts quarantined, `.claude/docs/` references rewritten, `context_paths` updated) or keeping `.claude/docs` as the write root. A legacy wiki index, empty ones included, is adapted in place automatically. A graphify build that is missing or behind `HEAD` is rebuilt in the background while the other categories run. Every provider.
- **`devteam migrate` converts a project that holds both v2 layouts.** An update that vendored the new tree at `.dev-team-agents/` and never removed the pre-v2.1.0 one at `.claude/dev-team-agents/` left a project every `migrate` refused with exit 4 (`reason: v2-install`), pointing at `migrate` itself: the plan only saw the pre-root tree, so the bind preflight refused the root one. Both are now quarantined, the root one under `v2-install/root/`; a vendored- or copy-mode bind beside a stale pre-root directory keeps its own root tree. **Security:** `migrate --apply` now refuses before any write when `.dev-team-agents` or `.claude/dev-team-agents` is a symlink leading out of the project, which could previously move the memory and `project.json` outside it. Every provider.
- **`devteam doctor` names every v2 install a project still holds.** On an unbound pre-v2.1.0 install it said the trees were under `.dev-team-agents/` (the pre-root branch never ran); it now uses the same message `bind` and `migrate` refuse with, and names a newer root tree sitting beside it. On a bound project a leftover `.claude/dev-team-agents/` was never reported; the leftover warning now covers it and the root tree, each under its own directory, and skips the tree a vendored- or copy-mode bind wrote itself (copy mode was reported before). Message text only; no `--json` key changes. Every provider.
- **Task board: agents, subagents and sessions update correctly (audit 2026-10-20).** A finished subagent's own todo items no longer block the session's done notification; a Codex agent never waited on is interrupted after 6 h like a v2 one; opencode and Codex child sessions no longer show up as extra board sessions; a concurrent rename is no longer overwritten; a record caps at 200 tasks; the board's Stop sub-script runs before the lints (`stop/00b-task-board.sh`, was `04b`). The app shows an **Interrupted** badge, counts idle sessions as active in a narrowed period, keeps live data after a late load error, keeps a project when one session is malformed (missing provider reads `unknown`), and tells same-name project tabs apart. Lost lock calls and unreadable records are reported on the CLI's stderr. `os.replace` is retried on a Windows sharing violation. Every provider.
- **Codex multi-agent v2 spawns are no longer marked failed on the task board.** In v2 (Codex desktop 0.163), `spawn_agent` answers a task path (`/root/<name>`) instead of an agent id, and the end of the agent reaches only the parent's rollout, as a `FINAL_ANSWER` message. The board now keeps the agent running and completes it at that message, read at `Stop`. The execution trace does the same, and reads the agent's tokens from its own child rollout. In Review windows for v2 reviewers are not fed yet. Codex only: Claude Code and opencode always return a runtime id.
- **`TESTS_REQUIRED` is honored on Codex- and opencode-only projects.** `fix`, `backend`, `frontend`, `fullstack`, `mobile`, `refactor`, `relayout` and `audit` read the test gate from `CLAUDE.md` alone, where those projects have no `## dev-team-agents` section, so `TESTS_REQUIRED=no` was ignored and tests ran anyway. Every gated command, `sprint` included, now resolves it through one rule (`skills/shared/auto-routing/SKILL.md` § Test Gate): read whichever of `CLAUDE.md` / `AGENTS.md` has the section; two different values go to the Contradiction Guard; an absent key means `yes`. The test specialists take the resolved value as their first activation signal. The compact routing block also gains rows for `mobile-developer` and `seo-specialist`, which had none. Every provider.
- **Reuse rules are enforced on what the session actually changed, and the agent is told.** `reuse-lint.sh` had four defects: it aborted (exit 128) in a repository without `origin/HEAD`, checked only committed `<base>...HEAD` changes, split a `\|` regex alternation across table cells, and treated an invalid regex as no match. It now covers committed, staged, unstaged and untracked changes and reports a broken regex. Its Stop hook used to pass a silent exit 1 that no provider shows. It now exits 2 with the findings, once per distinct set of findings, through the new shared `scripts/hooks/lib/warn-once.sh`, which `03e-adr-gap-check.sh` now uses too. Claude Code and Codex continue the turn to fix the findings; opencode logs them. Every provider.
- **`/devteam:frontend` prints which findings were resolved again.** The closing message after the review findings were applied had lost its three variants and ended on a dangling colon.
- **On Windows, the task board credits a PR or merge run after a Git Bash `cd /c/...` to the right project.** The `cd` target was resolved against the current drive, so a PR/MR created or merged from another bound project's checkout belonged to none. The MSYS drive translation `bind` already used is now shared (`paths.msys_drive_path`).
- **A non-ASCII password piped to `devteam auth` on Windows is no longer altered.** The CLI forced stdout and stderr to UTF-8 but read stdin in the Windows locale encoding (`cp1252`), so a password with an accent sent by the desktop app reached the account service changed, or the read failed. stdin is now UTF-8 too; a password typed at the console is unaffected.
- **`devteam bind` trusts a provider installer's ledger again, and `devteam migrate` takes over a v2 Codex or opencode render again.** The merge of the Windows symlink-stub branch (`d8d0f61`) kept that branch's copy of `bind.py`, `migrate.py`, `tests/test_migrate_doctor.py` and `CLAUDE-md/cli.md`, silently dropping two earlier fixes on `main`: binding a provider after running its installer by hand was refused as "not created by dev-team-agents" (ADR-0022 ledger), and a v2-rendered `.codex/` or `.opencode/` file was no longer recognised by `providers.is_v2_render`. Both are restored alongside the symlink-stub handling.
- **Fixed messages in commands follow the conversation language.** Commands told the model to `output exactly` English sentences ("Nothing to commit.", the no-findings line, the update and symlink results), and the first one written switched the conversation to English. The per-prompt `[DEVTEAM:LANGUAGE]` line now covers them; script output a command passes through is marked `output verbatim` and stays as written, and `helpers/agent-lint.sh` fails a command that says `exactly` for a script's output (project-context § Language Policy). Every provider.
- **The conversation no longer drifts to English when `language` is set to another language.** The main conversation saw the language only as a `Language: pt-BR` label in the session banner, while only agents loaded the policy, so long sessions switched to English, typically right after an English commit or session summary. The banner now states it as an instruction, and the new `user-prompt-submit/04-language.sh` restates it on every prompt as a `[DEVTEAM:LANGUAGE]` line (nothing when the language is English). Claude Code and Codex add it to the context; the opencode plugin re-emits it through `experimental.chat.system.transform`. `skills/shared/user-preferences` now reads `resolved/preferences.json` first (its snippet read the legacy `user-data/` path, absent on a bound project, and fell back to `en`) and agrees with `project-context` that a plan shown for approval is in the user's language. Every provider.
- **`supabase config push` no longer fails on the hosted rate-limit minimum.** `sms_sent`, `anonymous_users` and `web3` are 1 instead of 0 (the methods stay disabled); a test keeps every limit at 1 or more.
- **`devteam bind` on a pre-v2.1.0 install now carries `reason: v2-install`.** The refusal for a project still installed at `.claude/dev-team-agents/` set only `details.path`, so the desktop app never offered its migrate repair there, though the remedy is the same `devteam migrate`. Additive `--json` key; every provider.
- **`devteam migrate` no longer refuses a v2 install committed from Windows Git Bash.** There `ln -s` without symlink permission writes each v2 link as a small regular file holding an `IntxLNK\x01` + UTF-16LE stub (Cygwin's `!<symlink>` is the other variant), which `bind` read as project content and refused with exit 4 "already exists and was not created by dev-team-agents". `providers.read_link_stub()` now decodes those and git's own plain-text link files; a stub counts only when it is a regular file of at most 4096 bytes inside the project and its target resolves into `.dev-team-agents/` or `.claude/dev-team-agents/`. Recognised stubs are listed in `v2_copies`, quarantined (never deleted) and, with `--untrack`, removed from the index. Covers the Codex and opencode `skills/dev-team-agents` link too, and a `bind` over one now carries the `v2-install` reason (and the app's migrate repair) like Claude's.

### Added
- **Desktop app: projects sort by display name.** The Projects table now sorts projects by custom display name (or folder basename if no custom name is set) in ascending order, case-insensitive with numeric-aware sorting at both the root and inside folders. A new Name field in Project Settings lets you set a custom display name for each project and reset it to the folder basename. Display names are app-local in `settings.json` on this machine and never reach the CLI, `project.json`, or the store.
- **A write through `devteam integration call` asks you in the provider's own prompt (ADR-0032).** `devteam bind`/`sync` and the installers now write each provider's native approval rule: Claude Code `permissions.ask` in `.claude/settings.json` (also from the v2 `install.sh`), opencode `permission.bash` → `"ask"` as the last keys of `.opencode/opencode.json`, and a Codex `prefix_rule(decision="prompt")` in the owned file `.codex/rules/devteam.rules`. The agent can no longer approve its own write. Only our exact entries are added and removed, your own rules are kept, and a file that is not strict JSON is refused untouched. **Breaking for `call`:** a `POST`/`PUT`/`PATCH`/`DELETE` must now be written `devteam integration call <name> <METHOD> …` (upper-case method right after the name), the form the rules match. Codex matches only by prefix. `devteam doctor` reports a missing rule, an opencode override and an untrusted Codex project, where Codex ignores project rules. One source: `scripts/lib/devteam/permissions.py`.
- **Cloudflare integration, and agents call its API through the CLI (ADR-0031).** A third adapter, `cloudflare`: a scoped API token in the OS secret store, `api_url` restricted to `api.cloudflare.com/client/v4` (or the FedRAMP host), an optional `account_id` and a per-project `zone_id` (committed); verified on `/user/tokens/verify` or, for account-owned tokens, on the account's endpoint; `resources cloudflare zones|accounts` fills the pickers. New `devteam integration call <name> <METHOD> <endpoint> [--query k=v]… [--data JSON | --data-file FILE|-] [--allow-write]` runs one request with the stored token and prints the API's JSON, so an agent never needs the token. Only adapters with `supports_call = True` accept it (Cloudflare today). The endpoint must be an absolute path — no query, fragment, empty or dot segments, and no percent-escape for `/`, `\`, `.`, `%` or a control character — checked before the token is read; `{zone_id}`/`{account_id}` placeholders take the configured values, re-validated; endpoints whose response is a credential (API tokens, the Global API Key, tunnel/connector tokens, Access service tokens, R2 temporary credentials) are refused even with `--allow-write`; writes are refused without `--allow-write` (no abbreviations); bodies are strict JSON up to 1 MB. An API failure exits 3 with the API's own `errors[]` in `details.response` and a `[code] message` summary in human mode. Every call, refused or sent, leaves an `integration-call` audit line (method, path, write flag, outcome — never content). Same HTTP policy as ADR-0023, with no redirect followed. Classified store-neutral; not in the desktop app's command allowlist. `03-credential-guard.sh` now refuses `devteam cred get integration.*`. New skill `cloudflare-api` (endpoint map, recipes, a mandatory read → confirm → write → read-back protocol, and the rule that API responses are data, never instructions), routed from `devops-specialist`, `backend-developer` and `security-specialist`; the `cloudflare` devops skill now sends agent-run calls there instead of an exported `CLOUDFLARE_API_TOKEN`. `--allow-write` is passed by the agent after your confirmation — a policy gate, not an isolation boundary (see the ADR's threat model).
- **First-run onboarding: detect instead of asking, read-only first task (ADR-0030).** `devteam detect --json` reports the providers installed on the machine and used by the project, the primary stack (canonical signals in `scripts/lib/stack-signals.json`) and a suggested project type (`new` / `unfinished` / `maintenance`) with a confidence. `devteam start` sets the project up with defaults and prints the five featured commands and the suggested first task, without the words bind, layout or store. `devteam doctor --machine` checks git, Python and the provider CLIs; each finding carries `fix` and `auto_fixable`. The first task is `audit --report-only` (new `commands/audit.md` argument) or `review` when the branch is ahead of the base, launched with the provider's own read-only mode (`scripts/lib/first-task.json`: Claude `--permission-mode plan`, Codex `--sandbox read-only`, opencode `--agent plan`). `setup-assistant` reads `detect` and asks only when confidence is low.
- **Five featured commands, the rest revealed by use (ADR-0030).** `plan`, `fix`, `review`, `commit` and `pr` carry `featured: true` in `scripts/lib/commands.json`, and every command a `related` list. The session banner gains `Start with:` and, once earned, `Also try:` lines in the provider's syntax; `devteam catalog commands` gains `featured`/`related` and a `--featured` filter, and the app's catalog opens on the featured five. Use is recorded by a `UserPromptSubmit` hook in the new machine-local record `command-usage.json`. No command is removed or hidden from any provider.
- **Desktop app: first-run wizard and CLI install on macOS (ADR-0030).** Order: install the CLI, sign in, machine check ("Fix" only for `auto_fixable` findings; provider installs are copy-only), choose folder, confirm detected provider, stack and type, start the read-only first task in Terminal (macOS) or Windows Terminal / cmd (Windows); Linux offers copy only. On macOS the app runs `brew install dev-toolbelt/devteam/devteam` when Homebrew is present, otherwise it shows the `install-cli.sh` command to copy. `onboardingCompleted` in the app settings ends the wizard; returning users with projects never see it.
- **Codex banner rule follows the longer banner.** `install-codex.sh` now tells Codex to echo the banner up to the first blank line, and adapts the old "next three lines" rule in an existing `AGENTS.md`.
- **Release pipeline ready for its first run.** `release.yml`: the formula PR is its own idempotent job, Homebrew 7+ is ensured on the macOS runner, the tap publish fails with a clear message without `HOMEBREW_TAP_TOKEN`, and releases are created as drafts and published after upload. New `winget-manifests.yml` renders the CLI and app manifests from the release's `SHA256SUMS.txt` and runs `winget validate`. New `app-v*` jobs build, checksum and publish the app; signing and notarisation run only when the `MAC_CSC_*` / `APPLE_*` / `WIN_CSC_*` secrets exist, and the cask and app manifest are rendered only for a verified signed build, otherwise ADR-0027's unsigned beta stays in force. `ci.yml` accepts `app-v*` tags. The manual steps left for maintainers are listed in `packaging/README.md`.
- **Mandatory accounts with warn-only gate (ADR-0029).** `devteam auth login` signs you in via Supabase Auth (OAuth: Google, GitHub; email: passwordless code or password). The refresh token is stored in the Keychain on macOS, with DPAPI on Windows, and in a 0600 file on Linux (reported as insecure); the access token is never persisted. An entitlement token is signed, cached, and refreshed every 24 hours (or sooner for trial/banned accounts). The account gate starts in `warn` mode — it runs gated commands anyway, with a notice on an interactive terminal — so this release announces the requirement without breaking existing workflows. The next minor release switches to `enforce` mode and blocks commands until you sign in. Exempt: `auth *`, `version`, `path`, `compat`, `doctor`, `unbind`, `uninstall`, `export`, `quarantine restore`, and the hook plumbing `tasks *`. While blocked, `update` still installs the core so hook fixes arrive; only the project sync is withheld. Bans are a single service-role call (`ban-user`), and the packaging gate scans for service-role keys. The gate applies to every provider (Claude natively; opencode and Codex through installer gates). Sessions cache a usable license for 7 days offline. See § Account in `CLAUDE-md/cli.md`, `[PRIVACY.md](PRIVACY.md)` for data handling, and `[TERMS.md](TERMS.md)` for the legal framework.
- **A local account service for development.** `infra/supabase/dev-local.sh up|env|down|reset` runs the Supabase stack in Docker with mail in Mailpit and points a checkout's CLI at it through the test seam, which gains an optional `DEVTEAM_AUTH_TEST_ANON_KEY` (honoured only while the seam is valid). The entitlement function takes an optional `ENTITLEMENT_ISSUER`. Fixed: the email templates' `content_path` now resolves from the Supabase CLI workdir, which `supabase start` and `config push` both rejected before. The secret scanner skips gitignored files when scanning a git work tree.
- **The `devteam` CLI installs with its dependencies on Windows and macOS (ADR-0028).** Windows: `devteam-setup-<version>-<arch>.exe` (x64, arm64), a per-user NSIS installer with no elevation that carries its own CPython (the pinned embeddable distribution), writes `devteam.exe` (distlib's launcher), adds its `bin` to the user PATH, installs the bundled framework into the store and offers Git for Windows through winget; the uninstaller never touches the store. Built by `packaging/windows-cli/build.py` and attached to each `vX.Y.Z` release, with `SHA256SUMS.txt`, by `release.yml`'s new `windows-cli-installer` job, which smoke-tests a silent install on a Windows runner. macOS/Linux: `scripts/install-cli.sh` (`curl | bash`, or `--from .` in a clone) installs into `~/.local`, starts the Command Line Tools installer when Python or git is missing, and is safe to re-run. Both work from the first release that contains the CLI — every tag up to `v2.48.0` predates it, and the script says so. The CLI is upgraded by re-running its installer (or `brew upgrade`); `devteam update` moves only the framework in the store. The uninstaller removes only what the installer wrote, and an install directory not named `devteam` gets one created under it, so a `/D=` or `winget --location` can never make it delete a shared folder.
- **Desktop app: "Install the CLI" on the Windows no-CLI screen.** The main process reads the newest `vX.Y.Z` release the release workflow created, downloads the installer for the host architecture from GitHub hosts only (with a timeout and a size cap, one install at a time), refuses one whose SHA-256 is not the release's, writes it with a Mark-of-the-Web so SmartScreen evaluates it, runs its wizard (no shell) and looks again. The app also searches the installers' own directories (`%LOCALAPPDATA%\Programs\devteam\bin`, `~/.local/bin`), so a CLI installed after the app started is found; the remedy text names these installers instead of a clone.
- **The app's `app-v*` releases are published as pre-releases not marked latest** (`app/README.md`), so GitHub's latest release stays a framework `vX.Y.Z`, which `devteam update`, `install.sh` and the update check read.
- **Releases publish the Homebrew formula to the tap.** `release.yml`'s new `publish-homebrew-tap` job pushes the formula the macOS job just installed and tested to `Dev-Toolbelt/homebrew-devteam`, so `brew install dev-toolbelt/devteam/devteam` follows each `vX.Y.Z`. It needs the `HOMEBREW_TAP_TOKEN` secret and skips with a warning without it.
- **Hooks on Windows run with the CLI installer's Python when the system has none.** `scripts/lib/python.sh` falls back to `%LOCALAPPDATA%\Programs\devteam\python\python.exe` after `python3`, `python` and `py -3`.
- **Desktop app: an unsigned direct-download beta, with published checksums (ADR-0027).** The installers may be published as a GitHub Release from an `app-v<version>` tag, never through the Homebrew cask or winget, which still require signed artifacts. `npm run dist:beta` refuses to build unless HEAD carries exactly that tag and the tree is clean, then runs `dist:all`, which now ends by writing `release/SHA256SUMS.txt` (GNU `sha256sum` format; also `npm run checksums`). The installer list is shared with `zip-release.mjs` through `scripts/release-artifacts.mjs`. The build banner reads `DIRECT-DOWNLOAD BETA ONLY`, and `app/README.md` § Direct-download beta holds the publish steps and the download-page text (CLI install per platform, checksum check first, Gatekeeper and SmartScreen steps for the verified file only). The app's no-CLI screen on macOS gives the from-a-clone CLI install instead of a `brew install` line no published formula backs. App version 0.1.1.
- **Desktop app: odd/even rows in Local credentials.** Groups and fields alternate a faint `--muted` tint, counted per list (a group's rows start over) and over what a search leaves visible, so neighbouring rows stay apart at a glance in both schemes.
- **Task board: the Direct work card is named after its session, and renames reach the board.** The card shows the session's title (the Direct badge still names the kind; "Direct work" when the session has none). A rename shows up with no turn in between, ended sessions included: the view re-reads Claude Code's transcript `custom-title` and Codex's `session_index.jsonl` (cached by file mtime, so a `tasks watch` tick costs one `stat` per session), and the opencode plugin pushes a changed title on `session.updated` through the new `session-retitle.sh` hook and hook-only `devteam tasks retitle`, which changes the title alone. The view never writes. Task records gain an additive `transcript_path` (machine-local).
- **Task board: when a card was created and when it finished.** Every kanban card shows its creation date and `HH:mm` in the viewer's locale; *Time per step* drops the Done row and shows *Finished at* with the date and time instead. A Direct work card numbers its prompts in the order they were sent (the latest three shown at their real numbers, the earlier ones behind "+N earlier").
- **Task board: remote and infrastructure changes count as writes.** A shell call run through `ssh host '<cmd>'` is now judged by its remote command, and `docker`/`podman`/`docker compose`, `kubectl`, `helm`, `systemctl`/`service` subcommands that change state (plus `scp`/`rsync`) move the Direct work card to In progress; `docker ps`, `kubectl get` or `systemctl status` still only read. `docs/specs/task-board.md` § Direct work.
- **Task board: a read-only turn reaches the board too, in To Do.** Any tool call of the main session now feeds its "Direct work" card, not only edits and write-shaped shell commands. A turn that only reads (a `Read`, a search, `ssh host 'docker ps'`, `curl`) puts the card in To Do and leaves it there after Stop; a write moves it to In progress and Stop completes it. A To Do card is not counted as abandoned work and is retired at Stop when its turn created a plan or an agent. The app hides a To Do direct card once its last turn is older than the new **Keep unanswered direct work for** board setting (1–720 hours, default 24) — hidden, never deleted. Hooks fork python at most twice a turn (`.direct-` / `.directw-` markers). ADR-0018 amendment 2026-10-02; `docs/specs/task-board.md` § Direct work.
- **Task board: the session's own work is a "Direct work" card.** Edits and write-shaped shell commands the main session makes with no plan step in progress and no agent spawned in that turn now land on one card per session (`kind: "direct"`, additive `turns: [{"text", "at"}]` in `tasks list|watch --json`), on Claude Code, Codex and opencode. The card goes in progress while a turn works and completed at Stop, without raising `tasks.session_done`; each turn keeps a ≤100-character, secret-redacted excerpt of its prompt (20 turns kept; the prompt's first line sits owner-only beside the record during the turn and is deleted at Stop and SessionEnd). Hooks fork python at most once per turn (a `.direct-<session>` marker) and never for common read-only shell commands; a prompt forks none. Stored locally only; documented in `PRIVACY.md`. The desktop app shows a Direct badge and the turn list. ADR-0018 amendment; `docs/specs/task-board.md` § Direct work.
- **Task board: a worktree mark on cards started in a worktree.** Each task now records, at creation, whether the hook call ran inside a linked worktree — `worktree: {"path", "branch"}` in the task JSON (additive, `null` otherwise), with `path` relative to the main checkout when it lives under it (`.worktrees/feat/x`). The kanban card shows a folder-git mark only then, with a tooltip on hover and keyboard focus naming the path and branch. Captured on every provider from the hook call's working directory: Claude Code and Codex follow the session into a worktree it `cd`s into, while opencode (whose plugin now sends its `directory` as `cwd`) marks only sessions started inside a worktree. Tasks recorded before the update show no mark.
- **Desktop app: `npm run dist:all` builds the macOS and Windows installers in one pass.** Each `dist:*` script starts with `clean`, which empties `release/`, so running `dist:win` after `dist:mac` silently deleted the `.dmg`. `dist:all` runs one build and one `electron-builder --mac --win`, leaving the universal `.dmg` and the NSIS installers side by side, then zips the four installers into `release/dev-team-agents-<version>-unsigned.zip`. It needs a macOS host. Like the other `dist:*` scripts, CI never runs it.
- **Every agent a session spawns appears on the task board automatically.** A live `/devteam:backend` run asked one question and delegated to two agents without presenting a plan, so plan mirroring never fired and the board stayed empty. The hooks now record each spawn as a task (`kind: "agent"`, text `<agent>: <description>`), in progress on the spawn and done on its result — Claude `PreToolUse`/`PostToolUse` on `Agent`/`Task` plus the transcript hand-back at `Stop` for background agents and `PostToolUseFailure` (`failed: true`); Codex `spawn_agent` matched to `wait_agent` by the spawned agent id; opencode `task` before/after by `callID`. Provider built-ins (`BUILTIN_AGENTS`) and the review/QA agents are excluded — the latter keep driving the In Review column — and an owner's agent tasks are hidden when it also keeps a mirrored plan. Task JSON gains optional `kind` and `failed`; the app shows **Agent** and **Failed** badges. The Codex `PostToolUse` matcher is now `.*(wait_agent|spawn_agent|close_agent)`, so bound Codex projects need `devteam sync`. ADR-0018 amendment.
- **Integrations — account-level GitHub and Jira connections (ADR-0023).** Connect once per machine, use in every project. The CLI adapter for each service declares fields (API URL, email, project key), scope (account or project), and a resource picker (repositories, Jira projects). Tokens are stored in the OS keychain via the credentials layer, never in argv or logs. Account config (non-secret fields) lives in `data/integrations/<name>.json` (portable); project bindings (which repository, which Jira key) live in `<project>/.dev-team-agents/integration-settings/<name>.json` (committed, shared with the team). Last connection test (timestamp and status: connected, invalid token, rate-limited, unreachable) is machine-local in `data/machines/<machine-id>/integrations-status.json`. `devteam integration list|show|connect|test|disconnect|config get|set|unset|resources` is the CLI surface; `connect` reads the token from stdin only (empty stdin keeps the stored token) and runs the test; `disconnect` keeps the account config so reconnecting needs only the token. Desktop app: top-level **Integrations** tab for account-mode setup (token, test, disconnect, account fields); per-project **Integrations** tab showing project bindings and read-only account status. Each adapter is a Python class in `scripts/lib/devteam/integrations/`, so adding a third integration is a new adapter directory. HTTP policy: https only (loopback http allowed for tests), the token goes only to the configured origin, same-origin redirects only, 10 s socket timeout within a 20 s total deadline, 2 MB response cap. The token is bound to the origin it was stored for: changing the URL makes it stale until a new one is connected. The written shapes are `integrations: 1` (account) and `integration_settings: 1` (project binding) in the ADR-0014 gate. ADR-0010 audit trail records every stored-token read. ADR-0015 §7 is amended for the app's write-only token path.
- **Approved plans now show up on the task board.** `skills/shared/plan-mode/SKILL.md` § Task List Mirroring turns every approved plan's Steps table into the provider's native task list (Claude `TaskCreate`/`TaskUpdate`, Codex `update_plan`, opencode `todowrite`), moved with the per-step progress update, with step titles and ids frozen so a replan never duplicates work on the board. Found in a live session that planned a whole feature without one task-list call, leaving the board empty. Replans keep the original step numbers, a whole-list tool keeps one list per plan, findings leave In Review through a fix list added by replan, and an aborted run drops its pending steps. On Codex and opencode the softened plan gate of conditional commands now points at the rule, so their orchestrating session reaches it too. `agent-lint.sh` fails if the section disappears, a planning agent stops loading plan-mode (`PLAN_MODE_LOADERS`) or a plan-gated command stops pointing at it (`PLAN_MODE_COMMAND_EXEMPT` names the deliberate exceptions). Task text is capped at 2000 characters at capture, the bound the app already cuts to. ADR-0018 amendment.
- **A v2 project is migrated from the app's bind dialog, with no terminal.** Choosing a directory asks `devteam migrate` for a plan: no v2 install (exit 2) binds as before; a v2 install gets *Review migration* (the plan with the options on screen) and *Migrate*, which quarantines the old framework, keeps its memory, binds, and takes the old paths out of git's index — leaving one commit for the user. Found binding a real pre-v2.1.0 project, which the app could only refuse.
  - **`devteam migrate` converts both v2 shapes.** The pre-v2.1.0 one (`.claude/dev-team-agents/`) no longer needs `migrate-to-root.sh` first: its tree is quarantined, `.claude/user-data/` moves to `.dev-team-agents/user-data/` (layout 1, so `upgrade` offers the store next), `.claude/docs/` stays and joins `context_paths`, its `settings.json` hook entries are rewritten in place instead of duplicated, and links into the old tree the bind does not recreate are unlinked. An unregistered `project.json` left by a refused bind is adopted.
  - **`devteam migrate --apply --untrack`** runs `git rm -r --cached` on exactly the paths the plan listed — the index only, never the working tree, nothing committed. The one command that runs git on a user's repository, and only when asked (ADR-0015 amendment); a failure is reported in `untrack_problem`, not raised.
- **Task board — optional In Review column and review window tracking (ADR-0018 amendment 2026-09-30).** Tasks can move from In progress to an optional In Review column when a review/QA agent, review command (`/devteam:review`, `/devteam:qa`), or explicit prompt request triggers a review window. The window captures which tasks are under review, tracks review outcomes through a `review-result` marker emitted by the four review/QA agents, and releases tasks when findings = 0 (passed) or when all findings are fixed. The kanban always shows the four columns (To do, In progress, In Review, Done); a task enters In Review only through a review window and leaves when the review passes or its findings are fixed. Triggers: review/QA agents (`qa-specialist`, `code-reviewer`, `backend-reviewer`, `frontend-reviewer`) spawn detection via `PreToolUse` on `Agent`/`Task` (Claude), `PostToolUse` on `wait_agent` (Codex), or plugin `tool.execute.before` on `task` (opencode); review/QA commands via `UserPromptSubmit` (Claude/Codex) or plugin `chat.message` (opencode); explicit keywords (review, revisar, revisão, QA, testar, test) in prompts with negation awareness. Notifications: `tasks.review_findings` when a review records findings > 0. Hook events: Claude `PostToolUse` (marker: `TodoWrite\|TaskCreate\|TaskUpdate\|Agent\|Task`), Codex `PreToolUse`/`PostToolUse`/`SessionEnd`, opencode plugin `tool.execute.before`/`tool.execute.after` / `chat.message` / `session.idle`. Session records gain `reviews[]` array tracking review windows, pending markers, and outcomes.
- **Plugins: optional, per-project integrations declared by a manifest (ADR-0019).** A plugin is `plugins/<name>/plugin.json` in the core — requirements, config fields, actions, a status probe and hooks — validated against `plugins/_schema/plugin.schema.json`; the CLI, the hooks and the desktop app all read it and none names a plugin, so a new plugin is a new directory and nothing else (`plugins/README.md`). Settings are committed per project at `.dev-team-agents/plugin-settings/<name>.json`, shared by the team, and written locked and atomically. `devteam plugin list|show|enable|disable|config get|set|unset|run` (all `--path`, `--json`) is the surface: `enable` refuses a missing binary with exit 3 and its install hint, and seeds the config from the plugin's detect action; `run` executes only actions a shipped manifest declares, with a fixed interpreter and working directory, and a failing script is `ok: false` with the log tail rather than a CLI error. The written shape is `plugin_settings: 1` in the ADR-0014 gate. Hooks are dispatched generically by `pre-tool-use/02d-plugins.sh` (a pure-bash check, nothing forked when no plugin is enabled) and `stop/99a-plugins.sh`. `plugins/` is linked at `.dev-team-agents/plugins` in a bound project, as an optional core tree so older installed versions stay valid.
- **Desktop app — a Plugins tab on the project screen.** Opening a project now shows Preferences and Plugins. Each plugin is a card rendered from `plugin list`: a status badge, missing requirements with their install hint, an enable switch that says the setting is committed for the whole team, a config form built from the manifest's fields (including a list editor for path lists), and one button per action. A detect-style action fills the form's draft instead of saving; a long action shows its running state, duration and log. Every write is checked against the project's own `plugin list` answer before the CLI runs, and the five writing `plugin` commands are gated like the others.
- **Plugins are hardened against the repository they run in.** Settings are committed, so a cloned project chooses them: Graphify refuses absolute, `..`, leading-`-` and out-of-project source paths and strips copied symlinks that escape; every settings write locks its whole read-modify-write; `plugin run` kills the script's process group when the CLI is terminated, and the app terminates in-flight CLI calls on quit; `plugin list` reports invalid manifests instead of dropping them; the PreToolUse dispatcher emits one plugin hook's output. Graphify's build marker is `graphify-out/.build-commit` (per checkout, accepted only as a hex commit id), a refresh holds a per-checkout lock taken over atomically when stale, swaps `graphify-out/` so an interrupted build never leaves the project without a graph, and refuses `.git`, `.dev-team-agents`, `.worktrees`, its own output directories and the project root as source paths. A terminated `plugin run` gets SIGTERM and a 3 s grace before SIGKILL, and quitting the app cancels only running plugin actions, letting writes finish. The Plugins tab lists manifests the CLI reported as invalid.
- **Graphify's card reads at a glance, and paths are picked, not typed.** Status facts can carry a `tone` the app draws as a badge: `graphify-out/graph.json` shows a green *present* or an amber *missing*, and *Last build* is just the local `YYYY-MM-DD HH:MM`. A path setting can declare a `picker` (`directory` or `file`): the app opens the operating system's own dialog inside the project, the main process turns the choice into a project-relative path and refuses anything outside the project, `.git` or `.dev-team-agents`, and the path is added only on **Add**. Both keys are optional additions to `plugin.json` and the `plugin list` payload. The project screen no longer repeats the inheritance notice above its tabs.
- **Plugin cards are collapsible, and the Skills tab is "Global Skills".** Each plugin shows only its title, status badge, description, Enable switch and a chevron until expanded; the body stays mounted while collapsed, so drafts and running actions survive, and a card with unsaved edits or a running action stays open. The top-level tab that manages the providers' user-level skills now reads "Global Skills", matching its screen.
- **The Plugins tab explains an empty list.** A project on a core version older than the plugin system got "This version of dev-team-agents ships no plugins" and nothing to act on. It now names the version the project resolves to and says how to get plugins: `devteam update` for an unpinned project, `devteam pin --release` then `devteam sync` for a pinned one.
- **`helpers/plugin-lint.sh`** validates every manifest against the schema rules, checks that every script stays inside its plugin directory and parses, and runs in CI.
- **Task board — every agent's todo list appears on a cross-project Kanban board.** Agents keep a todo list for every session (Claude Code `TaskCreate`/`TaskUpdate`, Codex `update_plan`, opencode `todowrite`); hooks automatically capture and normalize them into per-session records, machine-local under `<state-dir>/task-board/`. The desktop app shows a **Board** with three columns (To do, In progress, Done), cards for each task with time spent in the current step, session context (branch, provider), and metadata (stale flag, duration history). `devteam tasks list` and `watch` are the CLI equivalents. Codex fires `PreToolUse` for `update_plan`, confirmed in the Codex source and pinned by a test replaying its exact payload. Notifications: `tasks.session_done` when a session's last open task completes; `tasks.session_abandoned` when a session ends with open tasks (Claude only). ADR-0018.
  - **Capture per provider:**
    - **Claude Code**: `PostToolUse` hook (matcher: `TodoWrite\|TaskCreate\|TaskUpdate`) → `post-tool-use/01-task-board.sh` (incremental for Task*, replace for TodoWrite)
    - **Claude Code**: `SessionEnd` hook → `session-end.sh` (marks session ended, raises abandoned notification)
    - **Codex / opencode**: reuse `PreToolUse` dispatcher, filter on tool name in bash before forking
  - **The record:** one file per session (`<state-dir>/task-board/<session-key>.json`), machine-local and never deleted. Tasks track status history (append-only, capped at 50 entries), duration per step, and ownership (main agent or subagent id). Derived state (stale, abandoned, per-step time) is computed on read from timestamps and configurable thresholds.
  - **Board settings:** app-local (stale threshold in minutes, done retention in days), like the project display name (ADR-0016). Not in `preferences.json`.
- **Notifications reach the user — through the desktop app.** Every trigger the framework had (context window near or past its limit, many turns with no commit, a stale `project.md` or session summary, a stale or never-run health check, `devteam upgrade` pending, broken links, an update available or applied, the tip of the day) was printed as a boxed `DEV TEAM AGENTS` banner on a hook's stdout — which no provider shows the user: `SessionStart` stdout is model context and `Stop` stdout is not displayed. Hooks now raise each one through `scripts/hooks/lib/notify.sh` into a per-project `notifications.jsonl` (suppression, dedupe, TTL, 200-line cap, no python), and the desktop app shows it as a native notification titled with the project's **name**, acknowledged as it is shown so it never appears twice, with a bell in the header holding the history (ADR-0017). Same hooks, same queue, under Claude Code, Codex and opencode. `stop/04-notifier.sh` is re-enabled on current paths, forks python once per Stop instead of up to six times, and raises each notice once per session or once per day instead of on every turn above a threshold.
  - **CLI:** `devteam notifications list`, `ack` (gated write; seen marks live in a separate file the CLI writes under a lock, so it never rewrites the queue a hook is appending to) and `watch` — a long-running stream that ends on stdin EOF or SIGTERM. `list` and `watch` need the machine layout, like `list`.
  - **App, background mode:** the stream lives in the main process, so closing the window hides it instead of quitting; a tray / menu-bar icon reopens it, lists recent notifications, pauses banners, or quits; one instance only; **start at login** is opt-in and shows what the OS recorded rather than the choice alone — on this unsigned build macOS reports `not-registered`, and the app says so.
  - **Verified on a packaged build**, not only in tests: a notice queued in a bound project is shown and acknowledged within ~1.5 s, including with the window closed; a restart does not replay it; a second launch brings the running instance forward; quitting leaves no `watch` process behind. The checklist is in `app/README.md`.
- **Global skills for Claude, Codex and opencode — `devteam skills list|show|install|remove`, and a Skills screen in the desktop app.** Lists every user-level skill each provider reads (`~/.claude/skills`, `~/.agents/skills`, `~/.codex/skills`, `~/.config/opencode/skills`), one row per physical directory with the providers that read it, and flags symlinks, framework-managed links and malformed `SKILL.md` files. `install` takes a folder, a `.md` file (a `SKILL.md` stands for its folder only when the folder carries the skill's name; otherwise that single file is the skill, so a `SKILL.md` lying in Downloads never copies Downloads) or a `.zip`/`.skill` archive, validates the frontmatter and the archive before writing, covers the chosen providers with the fewest roots (opencode also reads the Claude and `.agents` roots, so it gets no duplicate), stages every copy before swapping any into place and rolls back on failure, and refuses a name conflict (exit 4, `details.reason` `exists` or `managed`) unless `--replace`; `--link` symlinks a folder instead of copying it. `remove` never deletes: a folder goes to the store's quarantine, a symlink is unlinked and its target reported. Names are matched among a root's real entries, so `..` or a path can never reach outside it. `install`/`remove` are gated like every other write. The directory map lives in `scripts/lib/global-skill-roots.json`. ADR-0020.
- **Desktop app — every project preference is editable from a settings screen.** Clicking a project's name opens its settings: the 21 keys of `preferences-defaults.json` in six groups (General, Context & session, Memory & docs, Worktrees, Notifications, QA & CI), each with the control its type calls for — switches, numeric fields with units and digit grouping (`200,000 tokens`) plus presets, selects with a validated "Other…", radio cards for `worktree_commit_action`, and a nullable text field where empty means *auto-detect*. Validation happens as you type and nothing invalid reaches the CLI: ranges, BCP 47 tags, git branch names, a worktree directory that must stay inside the project, and the context warning required to sit below the critical level, drawn as a bar in tokens. **Every value shows which layer it came from** (`Default`, `Global`, `This project`, `Not opted in`), and a project-layer value offers *Reset to inherited*. Edits are staged behind a save bar (⌘S), leaving with unsaved edits asks first, and a save that fails part-way names the keys already written — the batch is not a transaction. **Writes go to the project layer only** (`prefs set/unset --scope project`); the main process checks every key against the project's own `prefs list` and every value against the same rules table the screen validates with, and turning `telemetry` or `auto_update` on asks in a native dialog the renderer cannot answer. *Reset to inherited* names the value it brings back, and the form is locked from Save until the reload confirms what was written. `prefs set` and `prefs unset` join the app's gated commands (ADR-0015 amendment). `suppress_notifications` is on/off only, because the CLI cannot write the per-type list form; `transcript_multiplier` is shown read-only as deprecated.
- **The project surface reads like a product, and is searchable.** Every change here came from running the app rather than reading it. Names replace UUIDs in the Projects table, the bind result and the upgrade dialog, with the `project_id` kept beside each in muted text — it is the identity the CLI actually understands, and a user debugging from the terminal needs it. **A project with no stored name falls back to its directory's basename, so no row renders a bare UUID**, including one bound from the terminal and never named in the app. The bind dialog leads with `Link (recommended)`, capitalises the mode titles, and relabels providers to the names people know them by (Claude Code (Anthropic), Codex (OpenAI), Opencode) while the values sent to the CLI stay untouched, because those are arguments and not display strings. A chosen directory gets a bordered confirmation carrying an icon and the word "chosen" — green alone is invisible to a colour-blind user and absent to a screen reader. Filtering over the loaded list: free text across name and path, a select for mode, checkboxes for providers with any-of semantics, because three checkboxes needing all three checked to show a single-provider project reads as broken the first time someone tries it. "No bound project matches these filters" is a different sentence from "nothing is bound yet".
  - **Project names are the app's own record, and the contract says so.** The framework has no concept of one: `devteam bind` takes no `--name` and `project.json` carries `schema`, `project_id`, `layout` and `context_paths` only. So the name lives in the app's `settings.json` keyed by `project_id`, it **never reaches the CLI's argv**, and it is stored only once a bind has succeeded — a failed bind leaves no name behind and a refused path never reaches storage. The limit is stated rather than left to be discovered: the name lives on one machine, does not travel with the project, and no other client sees it. Making it portable means a field in the committed `project.json` and a flag on `bind`, which is a change to the framework's public surface that a UI affordance is not on its own a reason to make.
- **Desktop app — a Credentials tab for creating and editing `.dev-team-agents/credentials.local.json` (ADR-0024).** The new **Credentials** tab on the project screen shows a create button when the file is missing, and a parse warning with line and column when it is not valid JSON. Otherwise it is a tree editor for a **free-form** file: add, rename, nest, move between groups and remove groups and fields, mark any field secret (`$secrets`) or any group production (`$production`, inherited by everything below it), and search keys and visible values. Secrets are write-only and never reach the app; renaming or moving one is a `move` the CLI performs, and its `$secrets` mark travels with it. A hash conflict warning appears when the file is edited by hand while the tab is open.
- **New CLI commands for the plaintext credentials file: `devteam cred local show|init|patch --expect-hash <H>` (ADR-0024).** `show` reads the file and never prints secret values; `init` creates it with the canonical template; `patch` applies JSON Pointer ops from stdin atomically, refusing on hash conflict to prevent a stale UI form from overwriting a hand edit. These three commands are the app's exclusive window onto the file — the forbidden `cred get` stays forbidden so no secret values can enter the app.

### Changed
- **winget: the CLI manifest's installer shape is decided.** `InstallerType: nullsoft`, asset names `devteam-setup-<version>-<arch>.exe`, and `Git.Git` as a package dependency. URLs and digests stay placeholders.
- **Desktop app: the app is named "Dev Team Agents" everywhere, not only in menus.** `productName` is now `Dev Team Agents`, so the Windows installer's title and wizard, its install directory (`%LOCALAPPDATA%\Programs\Dev Team Agents`), the macOS bundle (`Dev Team Agents.app`, its `CFBundleName` and Helper apps) and the bold menu-bar title all read it; the `CFBundleDisplayName` override and the NSIS `shortcutName`/`uninstallDisplayName` overrides are gone. Artifact file names keep the fixed `dev-team-agents-…` slug (`dmg.artifactName`, `nsis.artifactName`, `scripts/release-artifacts.mjs`), so download URLs, the cask `url` and the winget `InstallerUrl` are unchanged; the cask now names `app "Dev Team Agents.app"` and winget's `PackageName` is `Dev Team Agents`. Stored settings do not move: `userData` is pinned to `dev-team-agents-app`. A development run (`npm start`, `dev:app`) still shows "Electron" in the macOS Dock, because it runs the stock `Electron.app`.
- **Desktop app: the unsigned-build banner names the platform it is read on.** Windows was shown Apple Developer ID, `codesign`, `notarytool` and a `.dmg`; it now says the installer has no Authenticode signature and SmartScreen will warn. The banner's text is one paragraph again — each `<code>` had become a line of its own inside the alert's grid.
- **Desktop app: the Windows no-CLI remedy no longer calls the installer shape undecided.** The NSIS installer was decided in M4.3; the remedy now says that installer is the app's only, gives the from-a-clone install (`py -3 scripts\cli\devteam store install --from .`) and the `DEVTEAM_CLI_PATH` to set afterwards.
- **Credentials file location and creation: now `.dev-team-agents/credentials.local.json` in the project tree, not created implicitly (ADR-0024).** The v2 plaintext file moved from `.dev-team-agents/user-data/credentials.local.json` to the project root. It is no longer created by the installer or the health check; create it via `devteam cred local init`, the app's **Create file** button, or by hand. The file has no fixed schema any more: the starter template is two work-feedback settings and an `example` group, and the old `devops`/`app` categories and `agents` lists are gone from it (an existing file keeps them as ordinary data). `devteam doctor`, `sync`, `migrate`, and `upgrade` relocate legacy copies byte-for-byte (preserving mode 0600), quarantine blank or duplicate copies, and report conflicts without touching them. The file is still machine-local by classification (never exported/committed) but lives in the project tree (`.dev-team-agents/`), ignored by bind-managed `.gitignore`. This change resolves the blank-file bug: `devteam upgrade` moved the real file into the store while the agent-facing skills kept reading the old `user-data/` path, causing the setup health check to "repair" it by writing a blank template there, and the user saw their credentials vanish. One path for agents, the app, and hand editing ensures this cannot recur.
- **The task board shows each session's title.** The `tasks` view gives every session a `title` (string or null), and the app's kanban shows it in the session strip (cut by width, full text on hover) and in the session filter, which falls back to the short id for a session with no title. Additive: an older CLI omits the key and the app reads null.
- **Task-board notifications name the session by its title.** `tasks.session_done`, `tasks.review_findings` and `tasks.session_abandoned` read `Sessão "Notificações do…": …` — the title the provider shows, cut to 15 characters — instead of the first 8 characters of the session id, which they still fall back to. Claude Code's title comes from the last `custom-title` line of the transcript, Codex's from `session_index.jsonl`, and opencode's from a new `session_title` field the plugin sends (`client.session.get`). The session record keeps a `title`; `tasks record`, `mark` and `review-result` return `title_short`.
- **Desktop app: the project kanban is one row of columns that scrolls sideways.** Its responsive grid stacked the four columns 2×2 or 1×4 in a narrower window, so the board stopped reading as a kanban. The columns now sit side by side with a minimum width: they share the width when it fits, and the row scrolls horizontally (mouse, trackpad, or the arrow keys once the row has focus) when it does not. Columns are as tall as their cards, capped at the visible height of the page (measured, so the header and filters above are accounted for): a long Done column no longer stretches the page, its heading and count stay on screen, and its cards scroll inside it. The row is a tab stop only while it overflows, and snapping is proximity-based so opening a card's step times never jerks the row sideways. The cards' screen-reader-only text is contained by the scroller, so it no longer widens the window.
- **Notifications read calmer and in the user's language.** The desktop app's banner title is the project's name alone — the `⚠︎` / `‼︎` level prefixes are gone (a `critical` banner still stays on screen). `update.available`, `layout.upgrade_available` and `session.uncommitted` are now `info`: news and nudges, not problems — so `suppress_notifications: ["info"]` now silences the last two too. `update.available` ignores the level list and only `suppress_notifications: true` silences it, since with `auto_update` off it is the one way a user learns a fix shipped. A backlog summary banner holding a `critical` record leads its body with that record's message, since titles no longer carry the level. `uc_notify` takes `updated|available` instead of a level. Hooks render messages through one `devteam_msg <lang> <en> <pt-BR> <es>` in `lib/notify.sh`, replacing three copies of the language switch. Every `tip.daily` message starts with a localized label (`Tip: ` / `Dica: ` / `Consejo: `).
- **Desktop app — the Projects screen's actions sit with the table.** Sync all and Refresh moved beside New folder, in the same compact outline style, with icons (Refresh spins while the list reloads). The screen is titled "Projects", and "Bind…" reads "New project" with a plus icon. With no projects there is no table toolbar, so Refresh stays in the header.
- **Desktop app — the Projects table trades its Path column for Auto-update, Worktree and Notifications badges, and Pin and Unbind move onto the project screen.** The path is still reachable: it is the tooltip on the project name, and the red `missing` / `not checked` state sits beside the name. Each new column is a green *On* or muted *Off* badge from the project's resolved preferences, `—` when the CLI did not say; a muted-types list on `suppress_notifications` reads *On* with the types in a tooltip. Pin… and Unbind… are buttons in the project screen's header (Sync, Upgrade and Move to folder stay on the row); Unbind now needs an explicit "I understand" checkbox before its button enables, says that `project.json` and the project's memory are kept, and returns to the list once it succeeds.
  - **`devteam list --json` records gain `preferences`** (additive, ADR-0014): `{auto_update, worktree_active, suppress_notifications}` resolved for each project, each `null` when the version does not resolve or the layer is unreadable, so the table needs one call rather than one `prefs list` per row.
- **The bind dialog refuses a directory that is already bound.** Choosing a bound project — or a directory inside one, which the CLI would resolve to that project — turns the chosen-directory box red, says which project it is, hides the form and keeps Bind disabled, without asking the CLI anything. Paths are compared by whole components, so a sibling with the same prefix is not mistaken for the bound project.
- **The desktop app's dialogs fit the window.** A dialog is capped at the window's height; Bind and Upgrade keep their header and buttons in place and scroll only the body, so Bind / Migrate is always on screen. The bind form is tighter: the directory's Change… button sits inside the chosen-directory box, providers share one row, and the four modes are a two-column grid of option cards, each still carrying its consequence as its accessible description. The v2 notice's title no longer truncates.
- **Graphify is the first plugin.** Its refresh, detection, status and hint live in `plugins/graphify/`; enable and configure it with `devteam plugin enable graphify` or the app's Plugins tab. `detect` proposes source paths and manifests from the project's stack without writing anything, and `rebuild` forces a build and records its commit and time for the status line. **Refresh at session end is back as the opt-in `auto_refresh` setting, off by default** — the per-session cost that disabled it stays a per-project choice. A legacy `.dev-team-agents/user-data/graphify.json` is moved into `plugin-settings/graphify.json` by `bind` and `sync` (new file written first, then the old one removed), and read as enabled until then. `graphify-setup` now drives the CLI instead of writing the file by hand.
- **The desktop app says less when all is well, and shows where you are.** The "Compatible with this store" banner is gone: only an unknown or incompatible store earns one. The catalog no longer explains an unresolved project. A project's settings nav highlights the section being read, following the scroll and a click, with `aria-current="location"`. Table header rows no longer tint on hover, and every table's body rows are striped.
- **The desktop app has a new icon: the folder, `/d` and the asterisk on a white rounded tile.** It replaces the bare asterisk in the macOS bundle (`icon.icns`), the Windows installer and the Windows/Linux window icon (`icon.png`), and the development dock icon. The tile follows Apple's icon grid (824px on a 1024px canvas, 185px radius, soft shadow) so the dark `/d` stays legible on a dark Dock, and is committed as a brand source (`logo-icone-app.png`) generated from the original art by `build/make-icon.sh --tile`; the default path still needs only `sips` and `iconutil`. The brand guide records the app icon as its own composition — the symbol elsewhere stays the asterisk.
- **The desktop app's catalog is sorted, and skills are grouped by category.** Agents and commands list in alphabetical order; skills appear under one heading per category — categories alphabetical, `uncategorized` last, entries alphabetical within each — with a new category select that composes with the text filter. Ordering uses a fixed `en` collator, so it is the same on every machine. The Category column is gone, since the group heading carries it. All of it is client-side over the listing already fetched.
- **A bound project reaches the framework through `.dev-team-agents/scripts` and `/templates`, not a `core` pointer.** Each is a link into the resolved store version (a copy in copy mode), created for every provider, not only Claude — the Codex `hooks.json` and the opencode plugin call the same hook path. `.claude/settings.json` now names `.dev-team-agents/scripts/hooks`, the path a v2 install used, so the file no longer differs between layouts; the next `sync` retires the `core` link and rewrites its `core/scripts/hooks` entries in place, which is a one-time diff to `settings.json` in every bound project. A real directory at either path is a v2 tree: `bind` and `sync` now refuse such a project with exit 4 and point at `devteam migrate`, reversing last round's promise that a project bound over v2 keeps syncing — linking beside the tree is impossible and leaving it would run the hooks from the old v2 scripts.
- **The desktop app is "Dev Team Agents", and its build detail lives in the native About window.** Menus, window title, About panel, the macOS bundle display name and the Windows shortcut now read `Dev Team Agents`; `productName` and every artifact name are unchanged. The About tab added a day earlier is replaced by the platform's own About window (macOS app menu; a new Help → About on Windows), carrying the CLI path and source, store version, json contract, write actions and build, with the dock icon. The app's settings directory is pinned to `dev-team-agents-app` rather than derived from the app's name, so renaming did not orphan stored project names. The catalog lists names in the brand colour without the markdown view behind them (removed for now), no longer prints a project UUID, and every scrollbar follows the app's theme.
- **The desktop app shows no UUID anywhere, and its header carries only what matters on every screen.** The `project_id` that sat in muted text beside each name — in the Projects table, the bind result, and the pin, unbind and upgrade dialogs — is gone; `devteam list` in a terminal is where a debugger gets it. The header keeps the brand, the `unsigned build` warning and the store version; the CLI path and source, json contract, write actions and app build moved to a new **About** tab (recorded as an ADR-0015 amendment). The Projects table's *Resolves to* column is now **Version**, with a green icon when a project is on the store's current version and an amber one when it is not, each with a tooltip that is also its accessible name — and neither when the store has no current version, because "outdated" relative to nothing is not a claim the payload supports. Every action button has a tooltip (a withheld reason replaces it), row actions stay on one line, the providers filter label lines up with the other two, and the bind dialog shows only the directory picker until a directory is chosen.

### Deprecated
- **`scripts/graphify-refresh.sh` and `scripts/hooks/pre-tool-use/02-graphify-hint.sh`** are wrappers for one minor version: the first prints a notice and runs the plugin's refresh with `--if-changed`, the second is a no-op once a project has plugin settings. Use `devteam plugin run graphify rebuild`. The unused `stop/_disabled-99-graphify-refresh.sh` is removed; its logic is the plugin's Stop hook.

### Removed
- **`transcript_multiplier` is retired from the preferences schema.** It had been unused since context warnings started reading the transcript's last usage entry. It is gone from `preferences-defaults.json` and from `install.sh`'s fallback, so new installs no longer write it. A file that already holds it is left alone: the CLI skips it (no value in the projection, no "unknown key" report), `devteam prefs set transcript_multiplier` is refused as retired, `prefs unset` still removes it, and a v2 import lists it as ignored with reason `retired` (`RETIRED_KEYS` in `scripts/lib/devteam/prefs.py`). The desktop app no longer lists it.

### Security
- **Hooks from a nested checkout no longer run (ADR-0043).** After a Claude Code session `cd`-ed into a cloned repository or an installed package carrying its own `.dev-team-agents/`, the next tool call ran that checkout's hooks instead of the project's (credential guard included). A match below `$CLAUDE_PROJECT_DIR` now runs only when it shares the project's git repository; otherwise the project's own hooks run. Picked up by `devteam sync`. Codex and opencode launchers never follow a `cd`. **Behaviour change:** a non-git workspace folder opened above several installed repositories no longer runs those repositories' hooks.
- **Task board redaction and hook stalls.** Two regexes that took seconds to minutes on long hook payloads are linear now (task-text redaction, `glab mr merge` output). Redaction also catches `pass is …`, `*PASSWORD=`/`*TOKEN=` env forms, `curl -u`, `sshpass -p`, `redis-cli -a`, `docker login -p`, cookies, PEM private keys and `hf_` tokens.
- **opencode now enforces PreToolUse refusals (audit cross-os-providers).** The plugin discarded every hook's exit code and stderr, and the guards (`03-credential-guard.sh`, `02c-full-suite-guard.sh`) only acted on Claude's `"tool_name":"Bash"` payload, so the `git add -f credentials.local.json` refusal was a silent no-op on opencode. A hook that exits 2 in `tool.execute.before` now throws with its stderr, which blocks the tool; the plugin sends `tool_name`/`tool_input` aliases (except for `task`/`todowrite`, which the task board reads by opencode's own name); both guards accept opencode's `"tool":"bash"`.
- **Delegated installers refuse a provider directory outside the project (audit cross-os-providers).** A committed `.codex` or `.opencode` symlinked elsewhere (e.g. to `~/.codex`) made `install-codex.sh` / `install-opencode.sh` and `devteam bind` write managed hooks into that target. Both installers and bind's preflight now refuse it (exit 4 / conflict) before any write.
- **Standalone opencode and Codex installs ignore `credentials.local.json` (audit cross-os-providers).** Only the Claude installer and `devteam bind` added the ignore entries; the shared framework step now writes them to `.git/info/exclude` the same way bind does.
- **The installer never sources a library from the directory it is piped into.** Under `curl … | bash`, `install.sh` resolved its own directory to the caller's working directory and sourced `./lib/state.sh` from there. It now derives its directory only from a real `BASH_SOURCE` file and otherwise uses its inline fallbacks; a test pipes it into a directory holding a booby-trapped `lib/state.sh`.
- **Hook dispatchers feed the payload from a file, not a pipe.** The PreToolUse, PostToolUse and UserPromptSubmit dispatchers piped the payload into each sub-script; one that exited without reading stdin died of SIGPIPE (141) on payloads larger than the pipe buffer. Combined with the exit-2 precedence above, a block can no longer fail open on a large payload.
- **`release.yml` pins `ruby/setup-ruby` to a commit SHA**, the only third-party action in a job with `contents: write`, and `.github/dependabot.yml` keeps action pins current.
- **The local credentials file is never placed where git would commit it, and never handled through a link (ADR-0024).** Relocation makes git ignore the target before moving anything (and refuses if a negation would keep it tracked), reports a symlinked copy instead of following it, refuses a symlinked `.dev-team-agents`, and only takes a store copy when the registry binds that project to the checkout. `cred local show` redacts default-deny, including URL userinfo, URL query strings and pasted key material under otherwise safe names, and its `hash` is an HMAC keyed per machine rather than a plain SHA-256 a guess could be tested against. `install.sh` carries the file across its tree swap, which an update would otherwise have discarded.
- **Desktop app: Electron 39.8.10 → 44.5.1, Node 20.19.5 → 24.21.0.** Clears the two high advisories `npm audit` reported (Electron's popup and `<webview>` sandbox escapes and cross-origin protocol reads; `extract-zip` symlink traversal), which no Electron below 41.10.7 fixes, and every patched Electron needs Node ≥ 22.12. `.nvmrc` now pins the Node that Electron 44 embeds, and `engines.node` is `>=24.15.0`. Consequences: the macOS floor rises to 13.0, measured from the build's `LSMinimumSystemVersion` (`mac.minimumSystemVersion`, and the cask's `depends_on macos: ">= :ventura"`); the Electron binary now downloads on first launch instead of at install; and `clipboard.writeText` is async since Electron 43, so *Copy resume command* awaits the write and reports a failed one instead of claiming success. `jsdom` 26 → 30 and `@types/node` 20 → 24 retire the `whatwg-encoding` deprecation warning. `allowScripts` in `app/package.json` approves the `esbuild` and `electron-winstaller` install scripts, pinned to the reviewed versions, and denies `fsevents`. The renderer bundle is split into vendor chunks (`react`, `radix`, `icons`), so none exceeds Vite's 500 kB warning. The remaining `glob@7`, `inflight`, `rimraf@2` and `boolean` warnings come from inside `electron-builder` 26.15.3 (`@electron/asar@3`, `electron-winstaller`, `@electron/get@3`), the latest release, and run only at packaging time.
- **Hooks no longer paste file paths into inline python source.** `session-start.sh`, `lib/update-check.sh` (`uc_read_pref`, `uc_auto_update_enabled`), `stop/05-telemetry.sh`, `lib/agent-usage.sh` and the disabled `pre-tool-use/_disabled-01-check-updates.sh` built snippets like `open('$PREFS_FILE')`; a `'` in the project path broke them — the hooks then silently fell back to defaults (`language` en, no suppression, no auto-update) — and a crafted path could run code. Paths, keys and defaults now reach python as argv. One hook set serves Claude Code, opencode and Codex, so all three get it.
- **Desktop app: a dropped HTML file no longer gets the app's bridge, and a pin can no longer point a project at an arbitrary directory.** Audit `docs/audit/app-audit-2026-09-30.md`. Dropping an `.html` file on the window navigated to it, because `file:` was allowed wholesale, and the preload then handed that page every write channel. Navigation is now allowed only to the renderer's own `index.html`, `file:` requests only under the renderer's directory, and every IPC handler refuses a sender that is not that page's main frame. The chain it closed ran through `pin`: the version was never validated, and the CLI joined it onto the versions directory, so `/abs` or `../..` bound a project to foreign hook scripts. The app now accepts only a plain version name, and so does the CLI: `devteam pin` and `bind --pin` exit 2 on anything else, and a bad pin already in the registry is an environment error `doctor` reports instead of following. Also: `DEVTEAM_APP_DEV_SERVER` is ignored in a packaged build and matched by exact origin, DevTools are off in a packaged build, and the packaged binary sets Electron fuses (no `ELECTRON_RUN_AS_NODE`, `NODE_OPTIONS` or `--inspect`, asar integrity checked, app code only from the asar).

### Fixed
- **`devteam bind` trusts the installer ledger.** `install-codex.sh` / `install-opencode.sh` run by hand record what they wrote in `.dev-team-agents/.provider-owned-<provider>`, and ADR-0022 counts that ledger as proof of ownership in both layers, but `bind` ignored it: binding the provider afterwards refused the installer's own files as "not created by dev-team-agents". Ledgered targets (a directory entry covers what is under it) are now managed in the bind preflight; after a successful install the manifest records them and the ledger is moved to quarantine and listed in `retired`. A refused bind leaves it in place, and a file the ledger does not list is still foreign. Claude has no installer and no ledger, so it is unaffected.
- **A v2 install with Codex or opencode now migrates.** A v2 `install-codex.sh` / `install-opencode.sh` rendered real files (`.codex/agents/*.toml`, `.codex/skills/devteam-*/`, `.opencode/agents/*.md`, `.opencode/plugins/dev-team-agents.ts`), and the oldest of them kept no `.provider-owned-<provider>` ledger, so `migrate` refused the first one as "not created by dev-team-agents". `providers.is_v2_render` now recognises them by the structure the renderer has always emitted plus the framework's name (a ledger entry, file or directory, also counts); `migrate` names every file in its plan, quarantines them with the ledger under `v2-install/<provider>/<folder>`, lists them in `v2_copies` and `git_tracked`, and reinstalls them. A path a v3 bind manifest claims is never taken for v2 output, a project's own or edited file is still refused, and plain `bind` now refuses a recognised render with `details.reason: "v2-install"` so the app offers Migrate. Files are read only when regular, unlinked and at most 1 MiB. ADR-0022 amendment.
- **Hooks recover when a project's `.dev-team-agents/scripts` link disappears.** A `git rebase` onto a commit that still vendored `.dev-team-agents/scripts` deletes the bind link, and every hook then failed as an unread "non-blocking error" — the task board, session summary and notifier stopped silently. Bind now writes a `.dev-team-agents/core-dir` pointer (a plain file, like `state-dir`), and the hook wrappers of Claude Code (`.claude/settings.json`), Codex (`.codex/hooks.json`) and the opencode plugin fall back through it to the store's new `scripts/hooks/lib/self-heal.sh`, which re-binds the project (`devteam sync`, with the store's own CLI, no PATH needed) and runs the hook; if the link cannot be restored, the hook runs from the store and says so on stderr. `devteam doctor` writes a missing pointer. Existing projects get the new wrapper and pointer on their next `devteam sync`, which rewrites the committed `settings.json` / `hooks.json` hook commands.
- **Task board: a Direct work card no longer stays In progress after its session ended.** When no Stop ever reached the board — a `git rebase` that deleted the project's `.dev-team-agents/scripts` symlink mid-turn left every hook failing — the card sat In progress for good. Once the session is ended, the view settles it as Stop would: Done at the session's last activity, not abandoned. View only; the stored record is untouched. Run `devteam sync` to restore missing bind artifacts (`devteam doctor` reports them).
- **Version comparison follows semver precedence for pre-releases.** `versions.sort_key` and the update check's `uc_is_newer` now rank `2.49.0-dev.1` after `2.48.0` and before `2.49.0`, so a build ahead of the release is named as a pre-release of the next version instead of an invented patch (`2.48.900`), and the release is offered to it. Same check on Claude Code, opencode and Codex (`session-start.sh`).
- **Desktop app: version `0.1.0`.** `app/package.json` leaves the `0.0.0` placeholder for its own semver line; `CLAUDE-md/versioning.md` documents both lines.
- **Codex plan-approval gates and `AskUserQuestion` prompts fell back to plain-text lists, violating the quiz-first rule (ADR-0033).** Codex renders `AskUserQuestion` as `request_user_input` or `request_user_input_async`, but rejects both in Default mode unless an experimental flag is set. Optional commands now ask in conversation as a numbered list and mention the flag once; required commands (`plan`, `setup`) route to `/plan` or mention the flag. `devteam doctor` warns when the flag is absent in `~/.codex/config.toml: [features] default_mode_request_user_input = true`. Nested backticks in fallback text are fixed (regex correction).
- **opencode agents could not ask questions, and permissions were derived from a removed frontmatter key (ADR-0033).** Agents rendered with `mode: subagent`, so commands ran as subtasks where the question tool does not reach the root session; now `mode: all` so agents run in your primary session and appear in the agent switcher. Permissions now derive from a canonical set (`task: allow`, `question: allow`, `bash: ask`) written once per project, not from the removed `tools:` frontmatter key, which left every agent with `bash: deny` and no `question: allow`. The renderer accepts both `all` and `subagent` for backward compatibility.
- **Windows: CLI, lock and plugin fixes found by running the suite on a Windows runner.**
  - `devteam integration connect` / `cred set` hung when stdin was the `NUL` device (a hook, a script, `subprocess.DEVNULL`): Windows reports `NUL` as a tty, so `getpass` waited on a console that does not exist. A prompt is now shown only when the console API accepts stdin.
  - A hook-only command (`tasks record` and friends) blocked on an open, silent stdin on Windows, where `select()` takes no pipes; stdin is now read on a thread with the same deadline as on POSIX.

### Added (continued)
- **`devteam doctor` warns when the Codex experimental flag for interactive choices is absent.** In Default mode, plan-approval gates and `AskUserQuestion` prompts fall back to numbered lists unless `[features] default_mode_request_user_input = true` is set in `~/.codex/config.toml`. `devteam doctor` surfaces this as a warning with the snippet to add; the flag is off by default, experimental and not written by `devteam` (ADR-0022 ownership rules, ADR-0033). The health check includes the same warning.
  - Store locks: releasing could silently leave the lock directory behind when another process was reading `owner.json` at that instant (Windows refuses to delete an open file), so every waiter timed out; the release now retries. The stale-lock liveness probe no longer calls `os.kill(pid, 0)` on Windows, where that is `TerminateProcess` and would kill the lock's holder.
  - A timed-out plugin action on Windows waited its full runtime: under Git Bash a script's children are not in its Windows process tree, so terminating the script (or `taskkill /T`) left a `sleep` or a build holding the output pipes. The script now runs in a Job Object that is terminated as a whole, with no TERM grace (there is no TERM to wait for).
  - Plugin `bash` runtimes and the opencode/Codex installers resolve an absolute Git Bash on Windows (`devteam/shells.py`), never `System32\bash.exe`, WSL's launcher; `devteam bind` no longer accepts that launcher as the `bash` a delegated provider needs.
  - `devteam doctor` no longer warns that `credentials.local.json` is "readable by other users (mode 0666)" on Windows, a warning `chmod 600` cannot clear there.
  - The shell scripts run python in UTF-8 mode on Windows (`PYTHONUTF8=1` from `scripts/lib/python.sh`): the opencode installer crashed decoding its own command snippet under cp1252.
  - The Codex hooks merge no longer fails when the hooks file and the working directory are on different drives.
- **Upgrade no longer reports "malformed request" for a project whose memory is already in the store.** The Projects table offered Upgrade… on every row, and `devteam upgrade` on a layout-2 project exits 2, which the app titles "The app asked the CLI something malformed". `devteam list --json` now carries additive `layout` and `upgrade_available` per project, and the app disables Upgrade ("Memory is already in the store") when it is `false`. The refusal carries `details.reason: "up-to-date"` (exit code unchanged), which the dialog shows as a neutral "Nothing to upgrade".
- **Windows Git Bash: `python3` resolves to whatever Python 3.9+ is installed.** About 110 shell call sites assumed `python3`, which Git Bash often lacks or maps to the Microsoft Store stub, so preferences, telemetry, notifications and the task board degraded silently there. The new `scripts/lib/python.sh`, sourced by every hook dispatcher, installer and python-using library, tries `$DEVTEAM_PYTHON`, `python3`, `python`, then `py -3`, and defines an exported `python3` function only when `python3` itself does not work — macOS and Linux with `python3` on PATH are untouched. `devteam bind`/`sync` no longer refuses opencode or Codex for a missing `python3` and hands the installers its own interpreter as `DEVTEAM_PYTHON`.
- **Cross-OS and cross-provider fixes from the cross-os-providers audit (`docs/audit/cross-os-providers-audit-2026-10-02.md`).**
  - **Hook dispatchers:** exit 2 now wins over any other non-zero exit, so a refusal is not masked by an earlier sub-script's exit 1. `stop.sh` downgrades an exit 2 to 0 when the payload carries `stop_hook_active: true`, so a condition the turn cannot clear no longer re-blocks every continuation (messages are still printed).
  - **opencode Stop and compaction:** a Stop hook's exit-2 message is logged through `client.app.log`, and pre-compact output (stdout, else stderr) reaches the compaction context.
  - **Codex `hooks.json`:** the merge moved to `scripts/lib/codex_hooks_merge.py`; a malformed file is refused (exit 4) and left untouched instead of being reset to `{"hooks":{}}`; writes are atomic. The Unix command gains Claude's `env -u BASH_ENV -u ENV` prefix. On Windows the command is now `""<absolute Git Bash>" -c "<root walk>""` (outer quotes for `cmd /C`), so hooks run from a subdirectory and never resolve `bash` to WSL's `System32\bash.exe`.
  - **`install-opencode.sh`:** a JSONC or invalid `opencode.json` is refused (exit 4, untouched) instead of reporting success with no commands registered.
  - **`rollback.sh` re-renders opencode and Codex**; `update.sh` and `rollback.sh` continue past a failing provider re-render and exit 1 at the end.
  - **`devteam doctor`** checks hook wiring per bound provider (Codex managed events, opencode plugin) instead of `.claude/settings.json` only; **`devteam unbind`** removes the `devteam:*` command keys from `opencode.json`.
  - **Global skill roots** honor `CODEX_HOME` and `XDG_CONFIG_HOME` (an explicit `DEVTEAM_USER_HOME` still relocates every root).
  - **Linux/WSL:** `stat -f %m || stat -c %Y` captured GNU's filesystem dump on every session start; the new `scripts/hooks/lib/file-stat.sh` probes GNU first and validates the number. `migrate-to-root.sh` no longer uses BSD-only `sed -i ''`.
  - **macOS `/bin/bash` 3.2:** the no-python3 fallbacks in `install.sh` and `lib/state.sh` no longer use `declare -A`. CI gains a bash 3.2 feature gate (`.github/scripts/ci/06-bash32.sh`) and runs the provider-contract job on macOS too.
  - **Windows:** the render engine reads and writes UTF-8 with LF (it crashed under cp1252); the installer child environment keeps `SYSTEMROOT`, `TEMP`, `USERPROFILE` and the other variables Windows needs; Git Bash asks for native symlinks (`MSYS=winsymlinks:nativestrict`) and, where the OS refuses them, copies explicitly and says so instead of silently; `resume_command` is a PowerShell-safe `Set-Location -LiteralPath '…'; …` form.
  - **Desktop app:** on Windows the script CLI runs through `py.exe -3` / `python.exe` found on absolute `PATH` entries (it could not be spawned at all); relative `PATH` entries are never searched; the CLI environment keeps `TEMP`/`TMP`, `PATHEXT`, `COMSPEC`, proxy and `gh` token variables; project paths compare case-insensitively on macOS and Windows; the provider list lives in `app/src/shared/providers.ts`, tested against `ALL_PROVIDERS`.
  - **Homebrew formula** stages the `scripts/lib/devteam/integrations/` subpackage, which the `*.py` glob missed (the staged CLI failed to import).
- **A v2 install whose `.claude/` links became real copies now migrates, and a refused migration moves nothing.** A tool that copies a project dereferencing links (or a checkout without symlink support) turns `.claude/agents/dev-team`, `.claude/commands/devteam` and each skill link into real directories or text files. `bind` refused them as "not created by dev-team-agents", and `migrate` had already quarantined `.dev-team-agents/` and written `project.json` before the bind's checks ran — leaving a project `migrate` called "no v2 install" and `bind` kept refusing. Now `bind.v2_copy` recognises those copies only by framework content (agent/command `.md` names, a skill's frontmatter `name`, a link file's target), `bind` refuses them with `details.reason: "v2-install"` so the app offers Migrate, `migrate` quarantines them under `v2-install/claude/<folder>` and lists them in the additive `v2_copies` plan key (and in `git_tracked` for `--untrack`), finishes an interrupted migration on the same identity, and runs every provider's bind preflight (`bind.check`) before its first move.
- **Audit backlog pass (2026-10-02): 30 open fingerprints from `docs/reports/` closed.**
  - The Stop reuse-lint hook looked for a `reuse-guidelines.csv` nothing produces, so it never ran; it now reads `docs/development/reuse-guidelines.md`.
  - The full-suite guard matches a runner only when it is the invoked command (`cat jest.config.js`, `git log --grep=jest` and `cmake` are no longer blocked), treats explicit test paths and filters as scoped, accepts `DEVTEAM_FULL_SUITE_CONFIRMED=1` anywhere in the command, and no longer absorbs sibling JSON keys.
  - `session-start.sh` moves a `.worktree-session` left by a previous session to `worktree-session.stale` in the state dir instead of reusing its decision silently; `resume` and `compact` keep it.
  - The `/devteam:learn` nudge fired only in the case it should not: it now fires when the marker is missing or its commit differs from the branch tip. `learn.md` writes the marker after its own commits, with the run time.
  - `/devteam:merge` reads the worktree session from the main checkout first, so worktree finalization is reachable from both trees; flags are stripped from the target argument.
  - Coding agents' `## Worktree Isolation` pointed at this repository's `CLAUDE.md`, which is not shipped; they now delegate to `skills/shared/worktree/SKILL.md` § Decision Cascade. The four developer agents load `spec-gate` when a spec exists, so its Scope Lock reaches them.
  - opencode and Codex: the renderer now emits the `tool_rewrites` it loaded (`AskUserQuestion` → `question`, …) and describes tools with no equivalent instead of naming them; the `docs/development/` → `docs/` path rewrite is gone, so rendered agents and the shipped scripts agree on `docs/development/adrs/` and the reuse registry.
  - `new-adr.sh` escapes `&`, `|` and `\` in titles; `auto_learn_before_commit` is added to the no-python3 preferences heredoc and `docs/user-preferences*.md`, with a test over every mirror.
  - `comments-policy` routes to `references/`, not `sections/`; `orchestration` numbers its checks 1–6 and a single loop owns `ScheduleWakeup` rescheduling, capped.
- **Task board: Direct work only counts your prompts as turns.** A background agent's report (`<task-notification>`), a system reminder, or the model going on after a Stop hook no longer adds a turn to the Direct work card, shows as an empty "—" line, or moves a finished card back to To Do; acting on a report still moves the card to In progress. A prompt that opens with a blank line now keeps its first real line. `docs/specs/task-board.md` § Direct work.
- **Codex 0.160+: subagent events join the task board's v2 path, and `doctor` warns when `update_plan` is off (ADR-0018 amendment).** Codex 0.160 sends its collaboration tools glued to their namespace (`collaborationspawn_agent`, no dot): the board, the review window and the execution trace now read both forms, and a Codex card's text is the spawn's `task_name` (its `message` is encrypted). The new Codex-only `SubagentStart`/`SubagentStop` hooks link the child's agent id to its task, settle it the moment the child stops instead of at the parent's `Stop`, and fold a reviewer's `<!-- review-result -->` marker into its review window; the multi-agent v2 path stays authoritative and a task is never ended twice by the two sources, in either order. Neither hook feeds the execution trace, and Claude Code (its `Agent`/`Task` calls already reach Pre/PostToolUse) and opencode (no such event) are not given them. The two hooks must be re-trusted in Codex after `devteam sync`. `devteam doctor` warns (category `task-board`) when Codex's `update_plan` tool is off (`[tools.update_plan] enabled = true` in `~/.codex/config.toml`); `plan-mode` documents that the plan then cannot be mirrored. Reinstalling or unbinding Codex hooks now removes only devteam's own hooks from a group the user shares. Hardening: both dispatchers fail open and bound stdin; a child `agent_id` must be a plain identifier; a `wait_agent` pairs each review marker with its own agent; a later `errored` wait marks a task a stop ended as failed; `doctor` tells an unreadable Codex config from an `update_plan` that is off, a project `enabled = false` overrides the user's, and every Codex config read honors `CODEX_HOME`. Spawn-name validation now shares the execution trace's charset and 64-character limit (`review_triggers.AGENT_NAME_RE`) for every provider, where it allowed 128 characters. Known limit: same-type parallel spawns link oldest-first.
- **Desktop app — a second vertical scrollbar, and a save bar that floated mid-window.** Screen-reader-only text is absolutely positioned; with no positioned ancestor it was placed against the page and stretched the body, so the whole window scrolled on top of the content area and the header scrolled away. The content area is now that ancestor and the body never scrolls. The Discard / Save bar is fixed to the bottom edge of the window instead of sticking under a short form, with a spacer so the end of the form never hides behind it. Icon buttons in the Credentials editor have tooltips, and Remove is red.
- **The local credentials file no longer vanishes or reappears blank after `devteam upgrade` or a health check (ADR-0024).** Upgrade moved the real file into the store while skills read `user-data/`, and the health check then wrote an empty template there. The file now has one location, nothing creates it implicitly, and `doctor`/`sync` move a legacy copy back without changing its content.
- **A registered project that lost its `project.json` keeps its id, and the app offers Repair instead of a dead end.** A project bound once, whose `.dev-team-agents/` was later reset to the committed v2 tree, was refused by Sync ("v2 vendored tree … run `devteam migrate`") and by Upgrade ("not a bound project", titled *the app asked the CLI something malformed*), and `devteam migrate` would have minted a new `project_id` — a second registry entry for the same path, orphaning the first one's manifest, preferences and memory. `bind` and `migrate` now restore `project.json` under the id the registry already holds for that path (`registry.registered_id`), and both refusals carry a `details.reason` (`v2-install`, `not-bound`). The app reads it: the Sync failure toast and the Upgrade dialog offer **Repair…**, which opens the bind dialog on that project's directory — migrating a v2 install or re-binding under the registered id.
- **Background reviews reach the task board.** A live `/devteam:backend` run left its tasks in In Review as "result not read" although both reviewers ended with a marker. Three causes, all on Claude Code's background path (the desktop app's default): the `<result>` of a `<task-notification>` is HTML-escaped, so `&lt;!-- review-result: findings=N --&gt;` was never matched; `Stop` expired a window older than 6 h before reading the hand-backs that had arrived in time, which a turn waiting hours on a question makes routine; and a result read at a late `Stop` was dated at that `Stop`, so fix agents started meanwhile did not count as fixes. The result is now unescaped before its last line is read, hand-backs are scanned before the expiry (one handed back after the wait still expires), and a background result counts from its own hand-back time (the fix rule still resolves no earlier than the last fix finished, and a background agent's card ends at its hand-back too). Codex and opencode carry reports as plain text and were not affected. A session whose transcript was already scanned is not repaired.
- **Hooks run from the project root even after the session changes directory.** A live `/devteam:backend` run in a monorepo `cd`-ed into `apps/api` to read code, and from then on every hook failed with `.dev-team-agents/scripts/hooks/pre-tool-use.sh: No such file or directory`: the commands were relative, and the provider runs a hook in the session's current directory. The provider reports that only as a non-blocking error in the transcript, so the task board stayed empty and the credential guard, the full-suite guard and the Stop checks stopped running, with nothing on screen. The Claude Code and Codex commands now walk up from the current directory to the nearest one holding `.dev-team-agents/scripts/hooks` (so a package installed below the repository root, a worktree with or without its own hooks, and a directory entered through a symlink all resolve correctly; the nearest install wins), with `$CLAUDE_PROJECT_DIR` as Claude's fallback; the opencode plugin spawns its hooks with `cwd` set to the project directory. Codex on Windows keeps the plain command, since `cmd.exe` does not honour single quotes. Both commands stay relative, so a committed `settings.json` still works on every clone. Run `devteam sync` to rewrite bound projects: it changes only our hook's command in place, keeping a matcher you chose, any key such as `timeout`, and any other hook in the same entry — before, a rewrite replaced the whole entry and dropped them.
- **Keychain writes no longer cut values at 128 characters or hang under a terminal.** The macOS backend stored a value through `security add-generic-password`'s `-w` prompt, which truncates at 128 characters (an Atlassian API token is ~190: Jira connect failed its read-back check) and reads from the controlling terminal instead of stdin (the desktop app started from a terminal, and `devteam cred set` run in one, timed out after 10 s). The command now goes to `security -i` on stdin with the value quoted, every `security` call runs without a controlling terminal, and values over 3072 bytes are refused with a hint. Items stay created by `/usr/bin/security`, so existing ones read without a new permission prompt.
- **The Jira `site_url` refuses an API path.** `https://<site>.atlassian.net/rest/api/3` was accepted and every call went to `/rest/api/3/rest/api/3/…`. A path containing `/rest/`, or any path on an `atlassian.net` host, is refused with the site root as the hint; a Data Center context path (`https://host/jira`) is kept.
- **`session-start.sh` notifications follow the `language` preference.** `symlinks.broken`, `docs.project_stale`, `docs.session_summary_stale`, `health_check.stale`, `health_check.never` and `layout.upgrade_available` were hardcoded in English; they now render in `en`, `pt-BR` or `es` like the update and Stop notices, falling back to English. One hook serves Claude Code, opencode and Codex, so all three providers get it.
- **`CLAUDE-md/preferences.md` and `CLAUDE-md/commands.md` no longer name `pre-tool-use/01-check-updates.sh`**, which is disabled; they point at `lib/update-check.sh` via `session-start.sh` and at `scripts/check-updates.sh`.
- **`/devteam:update` no longer reports an outdated v2 install as up to date.** `scripts/check-updates.sh` and `update.sh --check` both exec'd `hooks/pre-tool-use/01-check-updates.sh`, disabled and renamed when the check moved to SessionStart, so the check failed and the command read its empty output as "Up to date". `check-updates.sh` is now a read-only on-demand check: it always asks GitHub afresh and prints one line — `Update available: X → Y`, nothing when current or ahead, or `Could not check for updates: <reason>`, which the command reports instead of "Up to date". Step 3 no longer resets the TTL and ETag by hand. v3-bound projects are unaffected (`devteam update --check`).
- **The update check no longer offers a downgrade, or the version already installed.** `session-start.sh` treated any difference between `installed_version` and the latest release tag as an update, so a build ahead of the release (`2.48.900`) was offered `v2.48.0`, and a project on the release got a daily notice for it, since the tag carries a `v` the stored version does not. The same check gates auto-update, so with `auto_update` on, an install ahead of the release was **downgraded** to it rather than just notified. `uc_is_newer` in `scripts/hooks/lib/update-check.sh` now compares major.minor.patch numerically, ignoring the `v` and a pre-release or build suffix, and raises nothing for an unparseable version. The notice shows both versions without the `v`. Covers Claude Code, opencode and Codex, which all run the same `session-start.sh`.
- **`devteam bind` no longer touches the project's own opencode and Codex files.** The "never overwrite what bind did not create" guarantee held only for Claude Code. The opencode and Codex installers overwrote a project agent sharing a framework name (`cp -f`), deleted `.codex/skills/devteam-*` and a real `…/skills/dev-team-agents` directory, and deleted `devteam-*.md` from `.codex/prompts/` and `~/.codex/prompts/`; the bind then recorded `.codex/agents`, `.codex/skills`, `.opencode/agents`, `.opencode/skills` and `.opencode/plugins` as whole directories, so `unbind` quarantined the project's own agents and skills with them, `.git/info/exclude` hid new project files from git, and `.codex/hooks.json` was quarantined with the project's hooks in it. Now every provider follows one rule (ADR-0022): the installers answer `--list-targets`, `bind`'s preflight refuses a project-owned path at any target before the first write (exit 4, like Claude), the manifest records files instead of directories, `.codex/hooks.json` is a merged file (`codex-hooks`: committed, and `unbind` removes only the marked hook groups), and legacy prompt aliases are reported, never deleted. An existing directory-level manifest migrates on the next `sync` without moving anything of the project's. Run standalone, the installers keep a ledger in `.dev-team-agents/.provider-owned-<provider>`, refuse a conflict with exit 4, and accept `--adopt` to move conflicting paths to `.dev-team-agents/quarantine/` first — which `update.sh` passes. `tests/test_provider_ownership.py` runs the real installers for every provider in `providers.ALL_PROVIDERS` and fails if one is added without a case.
- **Every bind mode serves every provider.** `devteam bind --mode vendored` skipped the opencode and Codex installers, so a vendored project got nothing for them; it now installs them, with relative links and hook paths into the vendored tree so the committed result works on any clone. Two bugs of the same kind are fixed with it: under a `link` or `copy` bind the Codex skills link pointed at `.dev-team-agents/skills`, which a v3 bind never creates, so Codex saw no framework skills; and the installers wrote an unrecorded `.dev-team-agents/VERSION` and recreated `.dev-team-agents/user-data/` in a bound project. Vendored mode also refuses a project-owned path now, for Claude as well, instead of quarantining it (ADR-0022 amendment).
- **A first bind over a pre-v2.1.0 install failed halfway and left the project harder to migrate.** Found binding a real project from the app. That shape keeps the framework at `.claude/dev-team-agents/`, which the v2 refusal never looked at, so the bind went ahead and collided on the link the old installer had committed (`.claude/agents/dev-team`) — after writing `project.json`, and after the symlink probe had created `.dev-team-agents/`. `migrate-to-root.sh`, the one tool for that shape, refuses to move onto an existing `.dev-team-agents/`, so the failed bind blocked its own way out. `bind`, `migrate` and `doctor` now share one detector: the bind is refused in every mode, before anything is written, and pointed at `devteam migrate`, which converts that shape itself (see Added). Independently, every collision a bind can hit is checked before `project.json` is written, the probe removes the directory it created, and the "already exists" hint names `devteam bind` for a project that has nothing to sync yet.
- **Hook-only `devteam tasks` commands no longer hang on an open stdin.** `tasks record` (and the new `review-open`/`review-result`/`mark`) read stdin to EOF, so any caller that inherited a stdin nobody closed — the JSON contract sweep, a shell — waited forever. The payload is now read with a 5 s bound (`HOOK_STDIN_TIMEOUT`); hooks pipe and close, so they are unaffected.
- **The opencode plugin's `runHook` spawned the script but passed stdin via `exec`'s ignored `input` option, so every hook read empty stdin until timeout.** Plugin hooks now exec the script with stdin attached, fixing reviews, QA requests, and any plugin action from opencode.
- **The credential guard read heredoc bodies as commands, and missed commands after them.** It split a Bash command on `|`, `;` and `&` before discarding heredoc bodies, and flattened newlines to spaces. A session-summary entry that mentioned `credentials.local.json` in a markdown table, or after a `;` next to a word like "read" or "open", was refused as a dump; and anything on the line after a heredoc terminator was cut away with the body, so a real dump there passed. Heredoc bodies are now dropped by delimiter before segmenting, newlines separate segments as they do in the shell, and an unterminated `<<` (arithmetic, a quoted `<<`) keeps the text visible. `tests/test_credential_guard.py` is the guard's first test suite.
- **Desktop app: writes are no longer killed mid-way, and the UI can no longer get stuck.** From the same audit. Write commands (`bind`, `sync`, `upgrade --apply`, `skills install`, …) ran under the 20 s read timeout, so a slow one was killed half-applied and left a store lock every write then tripped over for five minutes; they now get five minutes. A timed-out call whose grandchild still held the pipes never settled; it now settles 500 ms after the process exits. In the renderer: unsaved settings of one project could reappear — and be saved — in the next project opened; a rejected IPC call left buttons, forms and the startup screen pending forever; a render error blanked the whole window (there are now error boundaries per screen and at the root); a failed project list had no retry; and closing the unbind, upgrade or bind dialog any way but "Done" left the list stale. `settings.json` is no longer rewritten over a file that failed to read (a hand-edited `cliPath` was lost), and its writes are serialised. A packaged build now keeps a rotating `main.log` for diagnosis. CI builds the app (`npm run build`) instead of only type-checking it, a missing CLI fails the real-CLI tests under `CI=true` rather than skipping them, and `npm run dist:win` exists for the Windows target.
- **`/devteam:health-check` wrote to the v2 paths in a bound project, so its own overdue warning never cleared.** It recorded `last_health_check` in `.dev-team-agents/user-data/state.json` while `session-start.sh` reads the `state.json` behind the `state-dir` pointer. On a project that had run `devteam upgrade`, categories 3 and 8 also recreated `user-data/` (a directory the upgrade retired) and backfilled a `preferences.json` nothing reads, and categories 9–11 looked for `state.json`, the local credentials file and the session summary where they no longer are — category 11 creating an empty session summary there. `setup-health-check/references/checks-list.md` now opens by resolving the state, memory and preference paths through `scripts/hooks/lib/data-dirs.sh` and whether state has moved to the store (`IN_STORE`), then routes a bound project's categories 1–3, 5 and 7–11: `devteam doctor` for links and scripts, `state_migrate_legacy` on the resolved state directory for legacy markers, `devteam sync` for a stale preference projection or `.gitignore` block, `devteam prefs set` for a value, and `devteam cred check` / `devteam cred import` for credentials. It never writes the resolved preferences, and never creates `user-data/` once state is in the store. Before an upgrade the `user-data/` `.gitignore` entry stays required, because that directory still holds the credentials file. A project that is not bound runs exactly as before.
- **`graphify-refresh.sh` records its build next to the graph, per checkout.** The script wrote the commit of its last build to `user-data/state.json`, and the health check read an older `.graphify-last-run` file the script no longer writes, so its "graph behind HEAD" check never fired. A first fix moved the marker into the main checkout's resolved `state.json`, which shared it across linked worktrees while each keeps its own `graphify-out/` — a worktree's build then made the main checkout skip a rebuild it needed. The marker is now `graphify-out/.build-commit`, versioned with the graph it describes; the old `graphify_last_run` key is read once as a fallback, in the main checkout only. Health-check Category 5d reads the new marker and reports the graph as behind only when a file was added, deleted or renamed under `targetPaths` — the script's own rebuild test — instead of after every commit. Also fixed: an empty `manifestPaths` aborted the build under `set -u` on bash 3.2 (macOS). `tests/test_graphify_refresh.py` covers all of it, including the worktree case.
- **The work-feedback gate lost its keys in an upgraded or imported project.** `skills/shared/work-feedback/SKILL.md` looked for the local credentials file only under `.dev-team-agents/user-data/`. After `devteam upgrade` that file lives in the directory the `state-dir` pointer names, and after `devteam cred import` the two `work_feedback_*` keys live in the credential reference files — so the gate fell back to its defaults and a `work_feedback_active: false` was ignored. It now reads the state directory first, then `<credentials>/<project_id>.json` and `global.json`, with the Read tool (the credential guard hook stops a shell read of the first file). The claim that the health check guarantees the keys exist is gone: in a bound project nothing recreates them.
- **`helpers/orphan-skill-scan.sh` reported three skill citations as duplicate loads.** "The Hard rule in `…/test-pyramid/SKILL.md`" in both test agents and "the dirty-worktree guard in `…/worktree/SKILL.md`" in `commands/merge.md` cite a rule in a skill the file already loads; `rule in` and `guard in` join the prose connectors the scan ignores, and every connector now has to start a word, so "safeguard in" or "foresee" no longer hides a load. A skill loaded twice is still reported.
- **`/devteam:version` printed `vunknown` and default preferences in a bound project.** It read `state.json` and `preferences.json` from `.dev-team-agents/user-data/`, the v2 location; a bound project keeps `state.json` behind the `state-dir` pointer and its preferences in `resolved/preferences.json`. The command now resolves both through `scripts/hooks/lib/data-dirs.sh`, the helper the session-start banner uses, from the main checkout root so it also works from a linked worktree or a subdirectory; outside a git repository it falls back to the current directory.
- **A project bound over a v2 install silently lost its preferences, and `devteam upgrade` then refused it.** The cascade reads the project layer from the store on every layout, so `.dev-team-agents/user-data/preferences.json` stopped applying the moment a project was bound — agents and the desktop app saw defaults and global values only — and `upgrade` later met the same file name at its destination and refused. `bind` and `sync` now import it: declared keys whose value fits the default's type go into the project layer, are read back, and only then is the file moved to the store's quarantine (`imported-preferences`) — never deleted. A value the project layer already holds wins; unknown or ill-typed keys are reported and stay in the quarantined copy. `bind --json`/`sync --json` gain `preferences_import` (additive, `null` without a file), the CLI prints one line for it, and the app's bind result says what was imported. ADR-0008 amendment.
- **The packaged macOS app aborted at launch** (`FATAL: Unable to find helper app`). Setting `CFBundleName` to "Dev Team Agents" made Electron look for `Dev Team Agents Helper.app`, while electron-builder names the helpers after `productName` (`dev-team-agents Helper.app`). No test runs a packaged build, so every suite passed; it was found by opening the `.dmg` build to check notifications. `CFBundleDisplayName` alone now carries the name (Finder, Dock); the bold menu-bar title of a packaged build reads `dev-team-agents` until `productName` changes.
- **Two `notifications watch` children could run at once.** A restart that landed while the first start was still awaiting its child found no handle to stop. Each start now carries a generation; a child from a superseded start is stopped as soon as it exists. Found on the packaged build, pinned by a test.
- **A code review of the notification work found four defects and ten smaller ones; all are fixed, each with a test.**
  - **A failing `watch` could never say why.** Under `--json` its error was an indented document, so the app read `{` as a protocol error and retried forever, and the exit-3 "unavailable" state was unreachable. The error is now one `{"event": "error", …}` line, even for a failure raised before parsing ends. The app lets a non-zero exit code win over an unparseable line, giving the child a second to exit on its own instead of killing it at once.
  - **One record with `"ts": null` broke `list`, `ack` and `watch`** until 200 newer lines trimmed it out, because the sort raised. Record keys are now type-checked, and a mistyped record is skipped like a malformed line.
  - **A control character in a message (an ANSI escape, a `\b`) made an invalid line**, and the notification vanished without a trace. `notify.sh` strips them.
  - **On Windows the login item was read back without the `--hidden` it was registered with**, so the app would have reported "not recorded" right after it was recorded. The check was against Electron's own typings, since `args` defaults to `[]`. Registering and reading back now share one `loginItemOptions()`.
  - **App:**
    - The losing instance of a double launch no longer reaches `whenReady`.
    - Concurrent notifications share one `devteam list` to name their project, and a failed listing is not cached.
    - A backlog of more than three records gets one summary banner, and acks run one at a time.
    - The backoff resets only after a child has stayed up for 30 s.
    - Closing the window quits instead of hiding when there is no tray to come back through. Windows `session-end` counts as a real quit.
    - A click on a notification is no longer lost when it lands before a fresh window has subscribed: the renderer takes the pending project once it listens.
    - A request that arrives over open settings is announced, then honoured when the user leaves them.
    - The bell is ordered by the record's time.
  - **CLI and hooks:**
    - `watch --interval` refuses anything below 0.01 s.
    - `watch` forgets ids its queues no longer report.
    - Append and trim in `notify.sh` run under a short `mkdir` lock.
    - Without a session id, the notifier's once-per-session keys fall back to once per day instead of `…:0`, which fired once and never again.
- **None of the framework's 138 project-relative paths resolved in a bound project, and two Stop gates were silently off.** The `core` pointer was documented as what made `.dev-team-agents/scripts/…` and `…/templates/…` work, but the text was never rewritten to `core/…`, so every one of them — `new-adr.sh` in `CLAUDE.md`, `graphify-refresh.sh`, `lib/state.sh`, the plan and ADR templates — pointed one directory too shallow. `03c-reuse-lint.sh` and `03d-design-token-lint.sh` look for their lint at that path and `exit 0` when it is missing, so the reuse-rule and design-token gates never ran in any v3 project. The test written for the pointer walked through it, which is the one path the text does not use; `tests/test_runtime_links.py` now binds this repository's real tree and fails on any cited path that does not resolve.
- **The v2 installers refuse to run in a bound project.** With `scripts/` linked at its documented path, `update.sh` would have re-vendored a v2 tree over the bind, `rollback.sh` restored one, `fix-symlinks.sh` repointed `.claude/` at directories a bind does not create, and a health-check `chmod +x` written through the link into the immutable store. `scripts/lib/bound-project-guard.sh` stops them on `project.json` and names the `devteam` command; `/devteam:update`, `/devteam:symlinks`, the update notice and the broken-symlink notice branch the same way, and the health-check fix patterns open with the v3 table. `ensure-claude-framework.sh` keyed "do not mirror" on the `core` pointer; it now keys on `project.json` or a linked `scripts`, since its `cp` would otherwise write through the new link into the store.
- **`bind` hid `.claude/settings.json` from git, so the hooks never reached a teammate.** The local exclude block listed every manifest path, the `settings` kind included — but that file is the project's own, merged into rather than generated. On a project that had not committed it yet, `git status` never showed it and `git add -A` skipped it; a project migrated from v2 escaped only because the file was already tracked. The block now takes only `bind.MACHINE_LOCAL_KINDS`, the same allowlist `doctor` uses for "must not be tracked", and the next `bind` or `sync` drops the line from an existing block. An existing test had pinned the defect ("git sees nothing under `.claude`") and now asserts the settings file is the one thing left to commit.
- **A project bound over a v2 install kept the v2 tree in git, and `doctor` said `ok`.** Found on a real project bound from the desktop app. `bind` replaced the relative links a v2 `install.sh` had committed with links into this machine's store — still tracked, so `.git/info/exclude` could not hide them — and left the vendored `.dev-team-agents/{agents,commands,skills,scripts,templates}` in place; `doctor` only looked for a v2 shape before `project.json` existed. The `bind` command now refuses a v2 install and points at `devteam migrate` (`--mode vendored` exempt; `sync` unaffected, because the check is in the command rather than in `bind()`). `doctor` reports a leftover v2 tree on a bound project, and both `doctor` and `migrate` list the machine-local bind artifacts git still tracks with the exact `git rm -r --cached` — never running it, and never naming `.claude/settings.json`, which is the project's own file.
- **The bind dialog reopened showing the last bind's result instead of a fresh form.** Found by the user binding a second project. The success path closed the dialog through the parent rather than through the dialog's own reset, so the previous "… is bound" summary stayed mounted. The whole form now resets on every open, pinned by a test — a defect of this shape comes straight back otherwise.
- **`projectNames()` was added to the bridge without an entry in `CHANNELS`**, so its channel string was declared twice as a literal, once in the main process and once in the preload, with nothing checking that they matched. That is exactly the drift `CHANNELS` exists to prevent for every other channel.
- **The desktop app's Windows leg stopped being a smoke test.** It ran **179 of 229** assertions when the runners were added; it now runs **203**, and the CI run is green on all three platforms. The blocker was structural: the fake-CLI fixtures are POSIX shebang scripts, and `invoke.ts` spawns the resolved path directly with `shell: false` — a security property, not a preference — so Windows, which honours no `#!` line and refuses `.cmd`/`.bat` without a shell, could not execute them at all. `app/test/fixtures/launcher.c` is a real Windows PE compiled from source at test time (never checked in) that runs `node <script> <args…>` and returns the child's exit code; `PASS_THROUGH_ENV` was **not** widened to carry a test variable, which was the tempting shortcut and would have let arbitrary code into a spawned child. No compiler on the runner means the affected tests skip, never a red suite.
  - Four platform defects were found closing it, each by measurement rather than inference. `CreateProcess` "must include the file name extension; no default extension is assumed", so a valid PE named `devteam` is not executed on Windows — the fixture now plants `devteam.exe`. Most of `resolve.test.ts` simulates `platform: 'darwin'`, which looks for an extensionless name the real host cannot produce, so those tests map to `'win32'` only when the host actually is Windows. `PATH` was joined with a hardcoded `':'` where Windows uses `;`. And the launcher re-joined argv with `_spawnv`, which does not escape an embedded double quote, so the handshake's inline `--client {"bind_manifest":1,…}` arrived mangled and the fixture died on `JSON.parse` writing nothing — the two failures were precisely and only the two scenarios that read an argv element. It now builds the command line with the documented rule the CRT's parser is the inverse of, **verified locally on macOS** rather than on the runner, because the quoting functions are plain C and the classic Windows argv bug is not worth discovering one CI round at a time.
  - **26 assertions still skip on Windows, for what the platform does not have rather than what the fixture cannot do**, and that is the honest residue: POSIX permission bits (NTFS has none, and `fs`'s emulated `mode` does not reflect ACLs), the SIGTERM escalation (`kill` there is `TerminateProcess`, immediate and unignorable, so there is nothing to escalate past), `HOMEBREW_PREFIX` (not a Windows concept, and `knownBinDirs('win32', …)` does not read it), the world-writable-directory refusal (`worldWritableDirProblem` is win32-disabled in production, so simulating `win32` would assert the opposite of the test's point), and `real-cli.test.ts`, whose subject is a python shebang script.
- **The app has its own icon, and the Windows installer has one at all.** The header showed the brand while the dock showed Electron's default atom, because `electron .` launches the stock binary — set now for development only, since a packaged build takes its icon from the bundle. Looking for the asset turned up the second half: `iconutil` is macOS-only and writes no `.ico`, so the Windows installer had no icon of its own. `build/make-icon.sh` now also emits a 1024px `build/icon.png` from the same padded canvas as the `.icns`, which electron-builder derives every other platform's icon from — no new tool, and no platform framed differently from another.
- **The header carries the brand lockup with the slogan cropped off.** It carried the symbol and the name as text because the brand guide warns against the slogan at a size that hurts its legibility; cropping the slogan removes that objection rather than overriding it. The crop is measured — decoding the transparent master's alpha gives the mark at rows 150..866 and the slogan at 1091..1274, so the cut lands in 224 rows of dead space — and `make-icon.sh` records the numbers and says to re-measure if the art is replaced. The brand pack has no transparent white-letter lockup, so the dark variant is the guide's own *negativa* on its solid black field, composited away with `mix-blend-screen` rather than a new treatment being invented for the mark.
- **CI runs on Windows and macOS, not only Linux.** All seven jobs ran on `ubuntu-latest`, so every Windows behaviour this repository claims was asserted by handing a pure function the string `'win32'` on a Linux host — and nothing had ever executed on Windows or macOS. The two jobs whose subject is portable now matrix over all three runners: `python` (the CLI's stdlib suite) and `app` (typecheck, lint, vitest), both with `fail-fast: false` so one platform failing cannot hide another's result. `lint`, `provider-contracts`, `slim-bootstrap`, `packaging` and `tag-name` stay ubuntu-only because their subjects are bash installers, shellcheck, ruby and jq. **This closes the execution gap, not the artifact gap** — `winget validate` and `winget install --manifest` still have never run, because they need an installer that has never been built.
- **The app diagnoses itself, not only the store.** `devteam doctor` covers the store, the machine, the registry and a project, and says nothing about the app — which it must not, because ADR-0015 makes the app a pure client and teaching the CLI to check its callers would invert that. So the app's own preconditions were observable and never evaluated, and the question a user actually asks ("is this app healthy, and is it too old for this store?") had no answer in the UI. `selfCheck()` is a pure synchronous function over values the bridge already returns — **no IPC channel, no preload surface, no new spawn** — reporting six categories (cli, version, declaration, settings, schemas, actions), with `status` as the worst level present. The Diagnosis screen now shows "This app" above "The store". It is what finally compares `min_app_version` against the app's own version, a value that had been read, displayed and never used. A store asserting no minimum stays `ok` rather than becoming a warning (that is today's state, on purpose); a handshake that did not answer is `warn`, because an unanswered handshake is not a passing one; a version string that cannot be ordered is reported as not comparable rather than silently passed.
- **The bind dialog recommends `link` and states what each mode costs.** Four bare radio labels, nothing preselected, and no hint that choosing `copy` means running `sync` by hand in every project after every update — which is the only thing the choice decides. `link` is now preselected and labelled recommended, each mode carries its consequence bound with `aria-describedby` so it is announced rather than merely adjacent, and both READMEs plus `CLAUDE-md/cli.md` say the same. **The CLI's `--mode` default stays `auto`**: it probes rather than trusting the platform name, so plain `devteam bind` on macOS or Linux already resolves to `link`, and changing a documented default of a public interface is a breaking change for scripted callers.
- **Desktop app — the project lifecycle is now writable (M4.3, second slice).** `bind`, `unbind`, `sync` (single and `--all`), `pin` (set and release) and `upgrade` (plan, then apply) are reachable from the Projects screen. ADR-0015 § 8 made this conditional on a real client having driven the declaration seam first; that condition is discharged, and the amendment records which commands remain deliberately unwired (`update`, `uninstall`, `store install|use|gc`, `export`/`import`, `migrate`, `prefs set|unset`, and every `cred` command) with the reason for each.
- **Two provenance rules behind the write surface.** Every write action names its target by `project_id`, resolved in the main process against the registry's own `list --json` answer before an argv exists — an id the registry does not know is refused with nothing spawned, so the renderer has no way to name a directory of its choosing. `bind` is the inverse, because it has no existing project to name: the main process opens the native directory picker itself and records the chosen path in a session-only offered set, and `bindProject` refuses any path not in that set.
- **`OperationResult.notice`** — a succeeding command's stderr, carried to the UI. `devteam bind` outside a git repository exits 0 with a complete payload and warns on stderr that the bind artifacts were added to no ignore file; the JSON has no field for it, so the app used to render a clean success and drop the one sentence that mattered.
- **Windows packaging shape for the app — decided: NSIS, per-user, unsigned by configuration.** `app/electron-builder.yml` gained a `win`/`nsis` block (previously absent on purpose, because the shape was undecided) and `packaging/winget/manifests/d/DevToolbelt/DevteamApp/0.0.0/` holds the three-manifest scaffold, expressing the CLI dependency via `Dependencies.PackageDependencies` — winget's closest equivalent to the cask's `depends_on formula: "devteam"`. MSIX was rejected (refused outright when unsigned, not merely warned) and MSI (needs WiX for no benefit here). `packaging/README.md` carries the comparison and lists every placeholder with who must fill it. **Nothing has run `winget validate`** — Windows-only, and recorded as unverified.
- **Security scanner pass — the previously unverified tier is now measured** (`docs/reports/2026-09-29/00-security-scanners.md`). `gitleaks` 8.30.1 over the full history: **658 commits, 0 findings**. `osv-scanner` 2.6.0 over `app/package-lock.json`: 592 packages, one vulnerable (`extract-zip@2.0.1`, dev-only, two advisories, **no patched version published** — so there is no remedy at all, not merely no non-breaking one; the dependency path is `electron` → `extract-zip`, it ships in no artifact, and CI's `npm ci --ignore-scripts` never executes it). `semgrep` 1.176.0 over 416 files: 16 actionable findings, all one theme (GitHub Actions pinned to mutable major tags, registered as a fingerprint), and 17 false positives each verified line by line — including one whose suggested remedy would have made the store's secrets directory world-readable.

### JSON contract

Written under this fixed heading because ADR-0014 § 2 step 3 requires it whenever an output shape or an exit code moves. **Contract version: `1` → `1` (unchanged)** — the CLI is unreleased.

- **`devteam migrate --json` gains `restores_identity` (plan) and `restored_identity` (`--apply`)** — the registered `project_id` a missing `project.json` was restored with, or `null`. **`details.reason`** is now set on the v2-install refusals of `bind`/`sync` (`v2-install`) and on the not-bound refusals of `sync`/`upgrade`/project commands (`not-bound`). Additive; exit codes unchanged.
- **`devteam migrate` gains keys and a flag, and its pre-root refusal is gone.** Plan: `layout`, `install_dir`, `adopts_identity`, `memory_moves`, `context_paths_added`. Apply: `layout`, `adopted_identity`, `memory_moved`, `context_paths_added`, `retired_links`, `untracked`, `untrack_problem`. `--untrack` is new and exits 2 without `--apply`. A pre-v2.1.0 install is now migrated (exit 0) instead of refused (exit 4). Both key sets are pinned in `test_json_contract.AppFacingKeySetContractTest`, since the app reads them.
- **New:** `notifications list` (`{notifications, count}`, each record the nine queue keys plus `seen`), `notifications ack` (`{acknowledged, count}`), and `notifications watch`, whose `--json` stdout is **JSON Lines** — the second documented exception to "exactly one document" after `cred get`. Additive. A failing `watch` writes its error as one compact line with `"event": "error"` added to the usual error keys, and `--interval` below 0.01 is a usage error (exit 2).
- **`devteam sync` on a project bound over a v2 install: exit 0 → exit 4 (conflict)**, with the same `migrate` hint as `bind`. `bind --json` reports `scripts`/`templates` artifacts where it reported `core` — content, not shape; no key changed.
- **`devteam bind` on a v2 vendored install: exit 0 → exit 4 (conflict).** The old outcome succeeded while leaving the project half-migrated, so it was a defect rather than a decided outcome (ADR-0014 § 2's carve-out); the contract is also unreleased, so `json_contract` stays `1`.
- **`devteam migrate --json` gains `git_tracked_artifacts`** on both the plan and `--apply` payloads — committed links a bind replaces with machine-local ones, alongside the existing `git_tracked`. Additive.
- **`devteam migrate --json`: `detected` gains `secondary`** — `null`, or `{install_dir, vendored_trees, vendored_files}` for a root v2 tree found beside a pre-root install. Additive (a new key inside a record); no top-level key or exit code changes.

### Fixed
- **Seven defects on Windows, every one found by the first execution of these suites on a Windows host** — the runners added in this same release paid for themselves before anything else did. macOS passed clean; Windows failed 33 of 420 python tests. **None was a test problem.**
  - **Native path separators reached strings that must be POSIX.** Relative paths were built with `Path` and emitted with `str()`. A git ignore pattern requires `/`, so `.dev-team-agents\core` in `.git/info/exclude` matched nothing and every Windows user's `git status` filled with bind artifacts. `bind-manifest.json` is how `unbind`, `doctor` and an idempotent re-bind recognise their own work, so a manifest written on Windows matched nothing anywhere. `vendored` mode's relative symlink target does not resolve in a POSIX clone, which is that mode's entire purpose. And `catalog --json` answered `agents\backend-developer.md` where every other platform answers `agents/backend-developer.md` — that one is the desktop app's contract under ADR-0011, so a Windows CLI was answering the app in a shape the contract does not describe.
  - **Absolute-path validation checked only the host's own flavour — a security gap.** `update` and `import` extract untrusted tarballs. `PurePosixPath("C:\Windows").is_absolute()` is `False` and `PureWindowsPath("/etc").is_absolute()` is `False`, so each platform waved through the other's escape shapes — including a drive-relative `\etc`, which pathlib calls relative and Windows resolves against whatever drive is current. `paths.is_absolute_on_any_platform()` takes the union and guards `project.validate()` and `update.safe_members()`. Pinned by tests that run on **every** host, because the gap was the flavour and not the platform.
  - **`devteam cred get` could hand back a secret with a trailing `\r`.** Its contract is "exactly the value and a newline, nothing else"; it wrote through text-mode stdout, which Windows translates. `TOKEN="$(devteam cred get …)"` strips a trailing `\n` and not a `\r`, so the carriage return rode inside the value into whatever consumed it.
  - **Any error message containing an em dash crashed on Windows.** A redirected stream defaults to the locale encoding there, commonly cp1252, and this codebase's own hints contain literal `—`.
  - **`doctor` reported `warn` on a perfectly healthy bind.** `os.readlink()` on Windows returns an absolute target carrying the `\\?\` extended-length prefix, which pathlib parses as a different anchor than `C:\`, so `relative_to()` raised on a symlink pointing exactly where it should.
  - **The app could resolve a `.cmd`/`.bat` shim it could never spawn.** `invoke.ts` uses `shell: false` — a security property, not a preference — and Node refuses to spawn `.cmd`/`.bat` without a shell, the hardening that closed CVE-2024-27980. Such a shim resolved and then failed on first use with an `EINVAL` naming no cause. It is now rejected with the constraint named; the names stay listed, because silence about a file sitting right there is worse than a rejection, and turning the shell on for this one case *is* the CVE.
  - **Every fixture holding a real git repository leaked on Windows.** Git marks its objects read-only and Windows refuses to unlink a read-only file, so `shutil.rmtree` failed with `WinError 5`.
- **One assertion was true only because CI had never run on Windows.** The `dpapi` probe was asserted unavailable "regardless of platform override"; on a real Windows host `ctypes.windll` exists and the probe correctly reports it available. `secrets.py` marked that backend UNVERIFIED precisely because it had never run on Windows. **It is now verified**: `SecretsDpapiRealRoundTripTest` drives the real `CryptProtectData`/`CryptUnprotectData` on the Windows runner — nine tests covering what no fake can reach, including that the stored blob is genuinely ciphertext (an assertion the existing reversible fake would fail), that `_dpapi_bytes_from_blob` copies out of the returned buffer before `LocalFree` releases it, and that a tampered blob is refused by DPAPI's own integrity protection rather than decrypting to something else. Proven to have executed rather than skipped: the Windows leg went from 422 tests / 30 skipped to 431 / 30, so all nine ran there, while macOS went to 431 / 9. Still unverified, and now named in the code rather than assumed covered: `_probe_dpapi()`'s failure branches, and behaviour under a roaming profile or a non-interactive service account.
- **`devteam doctor` sent a legacy project to the one command that cannot adapt it.** Every unbound directory got the same flat finding and the hint `Run devteam bind` — including a v2 vendored install and a pre-root `.claude/dev-team-agents/` install, for which `bind` is precisely the command that will not convert what is already there. The detection needed to tell them apart was already in the tree and unused: a v2 tree is now recognised with `migrate.detect()`, the same gate `migrate.plan()` uses rather than a second heuristic, and answered with `devteam migrate`; a `.claude/dev-team-agents/` tree is answered with `scripts/migrate-to-root.sh`. Reporting only — no repair runs and nothing joins `actions`.
- **A security claim that is false on Windows.** `secrets.py` described its fallback backend as "a mode-0600 JSON file". `os.chmod` on Windows can only flip the read-only attribute, so neither that 0600 nor the data store's 0700 directory mode is applied, and containment falls back to ACLs this code neither sets nor checks. It matters because a Windows user can land on this backend at all — `dpapi` is the one that should be reached there, and is now verified, so landing here means its probe failed. A 0600 claimed and not enforced is worse than one never claimed.
- **Three POSIX-only test groups now skip on Windows for a stated reason** rather than being made green by a weaker assertion: permission-bit assertions (NTFS has none, so `stat.S_IMODE()` reports a value the code never asked for), `test_release_bump.py` (its subject *is* a bash script, and two tests branch on `os.geteuid()`, which does not exist on Windows), and the staged-CLI run (Windows does not honour a `#!` line). The gates read the real host through `os.name`, never `paths.platform_key()` — that one is pinned by `DEVTEAM_PLATFORM` so a test can exercise another platform's store layout, which is the opposite question from what this filesystem can hold.
- **`fakeBridge`'s `buildInfo`, `resolveCli` and `handshake` were bare unconfigured `vi.fn()`s** in the renderer test support, so any screen that called them would have tripped over `undefined`. Given real defaults.
- **`devteam unbind` left behind the directories it emptied.** `.claude/agents`, `.claude/commands`, `.claude/skills` and `.dev-team-agents/resolved` stayed as empty directories — nothing broken, but four directories the project did not have before the bind and does not need after it. They are pruned deepest-first with `rmdir`, which is the whole safety argument: it refuses a directory that still holds anything, so a file a user put in `.claude/skills/` keeps its parent alive without the pruner needing to know about it. `.dev-team-agents/` itself always survives, because `project.json` and the two pointers live there. `removed_dirs` joins the payload — additive, so no `json_contract` bump under ADR-0014 § 2 — and the human output reports the count.
- **`devteam unbind` removed the pointers a layout-2 project needs to find its own memory.** `state-dir` and `memory-dir` were treated as generated projections and unlinked, the same as `resolved/preferences.json` — but `resolved` is regenerated from the preference cascade, and a pointer is not regenerated by anything after an unbind. The project was left saying `layout: 2` in `project.json` while nothing could resolve the store paths, so the next writer fell back to the in-project layout-1 path and created a fresh, empty `.dev-team-agents/user-data/state.json` beside a store copy holding the real state. They are now kept, reported in `kept`, and left in the local exclude block that the unbind otherwise clears — an entry unbind leaves behind still needs ignoring. Found by unbinding this repository, and verified by a full bind/unbind cycle on a throwaway project: pointers survive, no stub appears. `resolved/preferences.json` is still removed, asserted separately so the fix cannot drift into "keep every projection".
- **`devteam bind` refused on this repository, and `bind`/`sync` fought `upgrade` over `.gitignore`.** Two findings from actually running the commands. (1) `.claude/skills/release-prep/` shared its name with the shipped `skills/shared/release-prep/`, so bind refused at exit 4 rather than write a framework skill's symlink over a real directory. The two were never divergent duplicates — the shipped one is a generic checklist, the `.claude/` one a 10-step runbook for tagging *this* repository — so the fix is a rename to `repo-release-prep`, registered in `CLAUDE.md`, not a deletion. This resolves the twice-reopened fingerprint `ref-release-prep-skill-exists-twice-…`. (2) `bind` wrote the `.dev-team-agents/user-data/` ignore lines unconditionally, although a fresh bind records layout 2 and has no such directory — so every sync after an `upgrade` put back exactly what `upgrade` had retired, leaving a permanently dirty `.gitignore`. The entries are now layout-1 only, and the test that asserted the old behaviour was pinning the bug.
- **`devteam upgrade` did not exclude the layout-2 pointers it creates.** `.dev-team-agents/state-dir` and `memory-dir` hold an absolute path into one developer's store, so they can never be committed, and `upgrade` touched no ignore file after writing them. Narrower than it looks and the code says so: after a normal `link`-mode bind they are already excluded, because `bind` rebuilds the local exclude block from its artifact set and the pointers are artifacts. The case this closes is a block that does *not* have them — a `vendored` bind (which skips the exclude write), a checkout that became a git repository after it was bound, or a hand-edited block. The entries are unioned into the existing block rather than replacing it, which would have erased the 100+ artifact paths `bind` wrote. `git_exclude` joins the payload — additive, so no `json_contract` bump under ADR-0014 § 2 — and `local_exclude_file` moved from `bind` to `gitignore` now that two commands need it.
- **Write-action gating failed open.** Write buttons were enabled while `EnvironmentReport` had not yet arrived, which is precisely the window before the app has checked whether it can write its own schema declaration. It now fails closed, with the reason worded as a wait. The withheld reason also reaches assistive technology: a disabled button is not focusable, so a `title` on it alone was unreachable.
- **`EnvironmentReport.withheld[].command` had no specified format** — the one field both sides of the IPC contract must agree on with no type to enforce it, where a mismatch silently re-enables a withheld button. It is now pinned in the contract as the CLI's subcommand words, space-joined, matched exactly rather than by prefix.
- **`BuildInfo.noWriteActions` was typed as the literal `true`**, so admitting a write action required editing the type system itself. Replaced by `hasWriteActions: boolean`, with `mutatingCommandsRun` derived from the allow-list rather than hardcoded.
- **Leaked test temp directories.** `app/test/handshake.test.ts` cleaned up at the end of each test body, so a test failing earlier leaked a directory; moved to `onTestFinished`. 322 accumulated leftovers were removed, along with the Chromium profile Electron had written into the CLI's own store root before `app.setPath('userData', …-app)` fixed the collision, 173 keychain fixture items, and a stray `/private/tmp` bind that distorted every `devteam bind` under that directory.
- **`session-summary.md` had never been rotated** — 65 entries spanning 4.5 months, in a file agents load at startup. Trimmed to the 30-day window the Session Summary Rule specifies (14 entries); the other 51 were archived to `session-summary.archive.md` rather than deleted.
- **Stale test counts** in `docs/specs/v4-app-and-distribution.md`, in the three places that state them as current. The two dated Amendment Log entries keep their original numbers, because a log rewritten to match today stops being a log.
- **An installer URL placeholder that would have 404'd.** The app's winget manifest rendered the release tag's `v` prefix into the *filename* segment as well, but `nsis.artifactName` interpolates `${version}` without it.
- **Documentation corrections for M4.3 app slice**: Corrected test count from 102 to 133 in ADR-0015 amendment and `docs/specs/v4-app-and-distribution.md` (three instances); fixed `packaging/homebrew/devteam-app.rb` `zap` list to include `~/Library/Application Support/dev-team-agents-app` (the app's user data directory) and change logs path to `~/Library/Logs/dev-team-agents` (correct app name); clarified ADR-0015's "State of the tree" section to reflect that `app/` now exists; recorded in ADR-0015 § 5 that the resolution order table was corrected before commit, noting the divergence from what `app/src/cli/resolve.ts`'s comment claims; added amendment to ADR-0014 documenting the undocumented bypass where a declaration at or above the store's shapes passes unconditionally.

### Added
- **v3 milestone M1 — global core/data store, project bind and the `devteam` CLI.** The framework is installed once per machine instead of vendored into every project (325 files, ~2.3 MB, previously committed per repository). `scripts/cli/devteam` (python3, stdlib only) with the implementation in `scripts/lib/devteam/`: `path`, `version`, `store list|install|use|gc`, `bind`, `unbind`, `list`, `sync`, `pin`, `update`, `migrate`, `doctor`. Decisions recorded in ADR-0007 through ADR-0011; acceptance criteria in `docs/specs/v3-global-install.md`; reference in `CLAUDE-md/cli.md`.
- **Two stores with different lifetimes.** `core` holds `versions/<X.Y.Z>/` and a plain-text `current` pointer (not a symlink — that would put the Windows materialisation failure at the most load-bearing path in the design). `data` holds the registry, preferences, per-project directories and quarantine, and survives uninstall — on Windows it lives in the roaming profile. `$DEVTEAM_HOME` overrides both and is the test seam.
- **Per-project version pinning.** A project with no pin follows `current`; a pinned project stays put until released, so one `devteam update` can move nine projects and leave the tenth alone. `store gc` never removes `current` or a pinned version, and previews by default.
- **Three bind modes**, recorded in `registry.json` so a fallback is never silent: `link` (macOS/Linux), `copy` (Windows without native symlink support — `auto` probes rather than guessing from the platform name), and `vendored` (v2 behaviour, opt-in for CI, containers and air-gapped repos).
- **Committed project identity.** `.dev-team-agents/project.json` carries `schema`, `project_id` (UUID) and `context_paths`, so identity survives a re-clone, a directory move and a machine change. `devteam doctor` re-points a moved project by its identity, and **reports** rather than merges the fork case where two checkouts share one `project_id`.
- **`devteam migrate`** converts a v2 vendored install into a bind: previews unless `--apply`, moves the vendored trees into `data/quarantine/<date>/<project_id>/v2-install/` (never deletes), leaves `user-data/` and `docs/` untouched, and reports the `git rm -r --cached` the user must commit themselves.
- **`scripts/lib/devteam/quarantine.py`** — the No-Destruction Rule in code. Only symlinks (regenerable) are unlinked; every real file or directory dev-team-agents would otherwise remove is moved to a dated quarantine under the data store.
- **Python CI gate** (`.github/scripts/ci/03-python.sh`, blocking): byte-compile plus 78 unit tests. The repository previously had **no** python check at all — `01-lint.sh` runs shellcheck, which does not read `*.py`, and the most complex logic in the tree is now python.
- **`tests/`** — stdlib `unittest` suite for the CLI, stripped from the installed package by `scripts/lib/strip-tarball.sh`.

### Added — v3 milestone M2

- **Preference cascade in three personal layers**: shipped defaults → global user
  (`data/preferences.json`) → this project (`data/projects/<id>/preferences.json`). Resolved **on
  write** into `.dev-team-agents/resolved/preferences.json`, so agents keep doing one file read and no
  merge logic enters any agent body. `devteam prefs list|get|set|unset` reads and writes the layers —
  `list` names the layer each value came from, and writes never touch the projection.
- **Consent keys are withheld, not defaulted.** `telemetry` and `auto_update` resolve to `false`
  whenever no layer sets them, reported as `consent-withheld` rather than `defaults`, so "the user
  was never asked" stays distinguishable from "the user accepted the default". Carries over the v2
  `CONSENT_KEYS` rule into the cascade.
- **`layout` in `project.json`, and `devteam upgrade`** — a consented structure upgrade that moves a
  project's memory into the data store and leaves the project clean. `layout` is distinct from
  `schema`: `schema` is the file's format, `layout` is where the project's state lives. **No other
  command relocates memory**: `bind`, `sync`, `update` and `migrate` report a stale layout and stop.
  The upgrade previews unless `--apply`, copies every file, verifies each by sha256, and only then
  retires the original to quarantine; a populated destination aborts before anything is copied.
  Decision and the alternatives in ADR-0012.
- **A new project is born clean.** A bind that finds no `user-data/` creates the project on the
  current layout, so only projects that actually carry v2 memory ever have an upgrade to run.
- **`.dev-team-agents/state-dir`** — a one-line pointer with the absolute path of the project's state
  directory. `scripts/lib/state.sh` resolves it with a single file read, because asking the CLI would
  put a python subprocess inside every hook invocation.
- **`installed_version` is stamped by the bind.** `/devteam:version`, the session banner and
  telemetry read it from `state.json` and no v3 path wrote it, so a migrated project reported its v2
  number forever. Retiring the key and repointing those four readers stays open (ADR-0007); this
  makes them truthful now, without losing other keys in the file.
- **`context_paths` reaches the context loading order.** The first entry is the write root (`docs` by
  default); any additional entry is an extra knowledge folder, **read-only**. Documented in
  `skills/shared/project-context/SKILL.md` § Context Loading Order alongside how to resolve `layout`.
- **Store portability**: `devteam export` archives the data store (quarantine included);
  `devteam import` restores it, refusing a populated store without `--force` and rejecting unsafe
  archive members; `devteam uninstall` removes the core and **keeps** the data store unless given
  `--purge --yes`.
- **`data/` is split into a portable subtree and `data/machines/<machine-id>/` (ADR-0013).** An
  inventory of a populated store found exactly two record types carrying absolute paths —
  `registry.json` and `bind-manifest.json` — plus `state.json` carrying facts true only of the
  machine that wrote them (`installed_version` is *this* machine's core version). Those move under
  the machine subtree, together with `locks/` (a lock names a pid), the dot-markers (caches, ETags,
  day stamps) and `credentials.local.json` (values, not references — a secret that rides along in a
  routine export is a secret in one more place). What the user authored stays portable: preferences,
  session summaries, credential references, quarantine. `paths.is_machine_local_record()` is the one
  answer to which side a record belongs on.
- **`devteam export` is portable by default; `--all` includes this machine's records.** A portable
  archive plus each project's committed `project.json` is enough to rebuild a bind elsewhere with
  `devteam bind` — the registry and manifests are regenerated under the receiving machine's own
  identity instead of arriving full of paths that do not exist there. An import that carries no
  machine subtree keeps the receiving machine's own `machine-id` and `machines/`; promoting it
  verbatim would have left every bound project reading as unbound.
- **`devteam upgrade` splits the v2 memory directory as it copies** — `session-summary.md` and the
  project preferences to the portable subtree, `state.json`, the dot-markers and the secrets to the
  machine subtree. `.dev-team-agents/state-dir` names the machine one, because `state.json` is what
  reads through it.
- **`data/machine-id`** — one UUID per machine, created on first use with `O_EXCL` so concurrent first
  uses converge on one value. `DEVTEAM_MACHINE_ID` overrides it and is the seam that lets a test open
  the same store as another machine. Reported by `devteam path` and `devteam doctor`.
- **A store written before the split is relocated once**, from `cli.main` before any command reads the
  registry — otherwise every bound project would have read as unbound. Idempotent, `os.replace` per
  file so a record is never in neither place, and it quarantines rather than overwriting an occupied
  destination. It moves nothing inside any project.
- **No synchronisation exists or is implied.** ADR-0013 makes one possible; `export`/`import` stay
  explicit and manual.

### Added — v3 milestone M3

- **`devteam cred` — credentials as references, values in the OS secret store (ADR-0010).** v2 kept a
  plaintext `credentials.local.json` in the project tree, which conflates two different things: *which*
  credentials a project needs, which is worth reviewing and diffing, and *what they are*, which must
  never be either. The two are now separate. `data/credentials/global.json` and
  `data/credentials/<project_id>.json` hold references — `purpose`, `source`, `ref`, `scope` — and are
  portable precisely because they hold no value. Commands: `cred list`, `get`, `set`, `unset`,
  `import`, `check`, `backends`, with `--global` to act on the shared layer.
- **Three value backends, probed rather than guessed.** `keychain` on macOS through `security`, `dpapi`
  on Windows through `ctypes` and `CryptProtectData`, and `insecure` — a mode-`0600` JSON file that is
  **not encrypted** and is reported loudly by `devteam cred check` and `devteam doctor`, because a
  last resort that looks equivalent to the other two is a trap. The `age`/`sops` backend ADR-0010
  lists is **deferred and deliberately absent from `BACKENDS`** rather than present-but-unavailable:
  it needs a passphrase per run and the CLI has no interaction model for that, and a declared surface
  with no implementation drifts. `dpapi` is implemented but **unverified on real Windows hardware**.
- **A value never reaches argv.** `devteam cred set` reads it from stdin — a prompt without echo when
  interactive, the pipe otherwise. A secret in a command line is in the process table for every other
  user on the machine and in the shell history of this one. The `keychain` adapter passes it through
  `security`'s stdin for the same reason.
- **`devteam cred get` writes the value to stdout and nothing else, and refuses `--json`.** That makes
  `TOKEN="$(devteam cred get k)"` work without a parser, and it is a deliberate, documented exception
  to the `--json` contract: wrapping a secret in a document puts it into a structure a client is
  likely to log. An exception to a stated contract is recorded next to the contract rather than left
  to be discovered.
- **Every read is scope-checked and audited.** `data/machines/<machine-id>/projects/<project_id>/audit.log`
  is append-only JSONL: who, when, which key, which layer, what outcome — and never the value, nor
  anything derived from it, not a length or a hash or a prefix. A scope refusal and a missing value
  are audited too, since a failed read is exactly what an audit trail exists to show. The log is
  **machine-local**: it records reads that happened on *this* machine, and two machines appending to
  one portable log would need merge semantics nothing here has.
- **`devteam cred import` migrates a v2 file, opt-in, on a named path, and never scans for
  candidates.** Ordering is copy → verify → retire, the same one `devteam upgrade` uses: each value is
  stored and read back before anything is given up, and the original is **moved to quarantine**, never
  deleted. `work_feedback_active` and `work_feedback_interval_minutes` are not secrets and are carried
  across as plain values. The no-scanning rule has a proof case in this repository: its root-level
  `credentials.local.json` is read on purpose by `docs/prompts/posthog-metrics-report.md`, and an
  importer that looked for candidates would have moved somebody's working file.
- **A `PreToolUse` guard** (`scripts/hooks/pre-tool-use/03-credential-guard.sh`) refuses the obvious
  spelling of dumping a credential store and warns on echoing a resolved value. It is **hygiene and
  auditability, not a sandbox**, and the implementation says so in those terms: it matches command
  text, so `c""at`, a variable, base64, a python one-liner or a here-doc walk past it, and it sees
  only Bash tool calls — `Read`, `Grep` and MCP tools are invisible to it. It is tuned hard for
  precision because a false positive gets a hook deleted, and it carries an escape hatch
  (`DEVTEAM_CRED_READ_CONFIRMED=1` as a command prefix) for the same reason. What it buys is a loud,
  attributable stop on the spelling an agent reaches for by default, and a pointer at the one read
  that audits itself.
- **An unrecognised backend name is a finding, not a parse error.** Validation refused any `source`
  outside the built-in list, which meant a reference file written by a newer CLI, or restored from a
  machine with a backend this build lacks, made `devteam cred list` and `devteam doctor` fail hard on
  a file they should have been able to describe. It also made the resolver's own `unknown-source`
  finding unreachable — dead code, which is how the defect was noticed. Structure is validated; the
  set of known backends is reported, and a read of such an entry fails at use time with the backend's
  own error.
- **The guard also refuses a force-add of the v2 plaintext file.** ADR-0010 names the concrete blast
  radius in its own Context — one force-add away from a public repository — and a guard that covered
  reading but not committing would have missed the only failure that cannot be recalled. Three tiers:
  a named protected path with the force flag is refused; a sweep (`.`, `-A`, a directory, a glob) with
  the force flag is refused **only when something protected actually exists beneath the target**, so
  force-adding an ignored build artifact stays silent; and without the force flag nothing fires,
  because git already skips an ignored file. Read-only git subcommands (`log`, `show`, `diff`,
  `blame`, `grep`) stay silent — the two git subcommand lists, one exempting and one refusing, sit
  next to each other with a note that every other subcommand is in neither on purpose.
- **Deliberately uncovered, and recorded so the gap is not "fixed" into noise**: `git update-index
  --assume-unchanged`/`--skip-worktree`, and a `.gitignore` edit that un-ignores a protected path.
  Neither is decidable from command text — the first is one step of a sequence whose danger lives in
  the other steps, and the second depends on the interaction of every pattern in the file plus the
  nested ones below it, which means asking git after the fact rather than matching the edit.
- **`devteam doctor` reports credential drift**: a reference whose value is gone is a `fail` because
  the credential cannot be used at all; a value in the plaintext backend is a `warn` because it works
  and the user may have no alternative on their platform.

### Added — v3 milestone M4.1 (the contract the desktop app needs)

ADR-0011 makes the desktop app a **client of the CLI**: every screen invokes
`devteam <command> --json` and nothing about bind, preferences or credentials is
reimplemented in the app. The ADR states the price plainly — "a stable JSON contract on
every subcommand, with contract tests in CI" — and that contract was not tested, so M4
is split and the contract lands before the client. Building a pure client against an
unverified contract is building on sand.

- **`devteam catalog`** — `catalog` for a summary (valid with no subcommand, unlike
  `store`/`prefs`/`cred`), `catalog agents|skills|commands` for the entries, and
  `catalog show <name>` for one entry's metadata and body. It is the command behind the
  app's read-only browse screen, which had no command behind it at all, and it answers a
  question a terminal user also asks: which agents does this project actually have, and
  from which version. Three deliberate behaviours: it reads from the version the project
  is **bound to** rather than whatever tree you are standing in; it **creates nothing**,
  including not minting a machine identity; and a file with malformed frontmatter comes
  back flagged with its path instead of killing the listing, because a catalog that dies
  on one bad file is useless for finding the bad file. Frontmatter is read by a ~20-line
  stdlib reader rather than by adding a YAML dependency.
- **`devteam version --json` carries a `compat` block** —
  `{"json_contract", "min_app_version", "store_schemas"}`. ADR-0011's "compatibility is
  declared, not assumed": a client reads it before writing and degrades to read-only when
  the store carries a shape it does not understand. It **surfaces the schema numbers that
  already exist** (`project`, `project_layout`, `registry`, `bind_manifest`,
  `credentials`) rather than inventing a second versioning scheme beside them, and reads
  each from the module that owns it so no copy can go stale in the direction that tells a
  client it is safe to write. `unsupported_by()` treats a shape the client is **silent**
  about as unsupported: silence is not a claim of support, and treating it as one is how a
  client writes a structure it has never seen. `min_app_version` is `null` until an app
  ships — the field exists now so the first app can rely on reading it.
- **The `--json` contract is swept across the whole command surface**
  (`tests/test_json_contract.py`), with the commands **discovered from the parser** rather
  than a hardcoded list — a hardcoded list goes stale the moment someone adds a command,
  which is the exact failure the sweep exists to prevent, so the walk asserts its own
  integrity too. Every command, in three store states, must exit in {0,1,2,3,4}, put
  either nothing or exactly one parseable document on stdout, carry `ok`, and keep
  warnings on stderr in both modes. `update` and `uninstall` are excluded by name with a
  stated reason. `cred get`'s refusal of `--json` is pinned as **conforming** so nobody
  later "fixes" the sweep by making it emit the value. No violations were found.
- **`devteam compat`** — the reader the published numbers were missing. Bare, it reports what the
  store requires; with `--client '<json>'` or `--client-file <path>` it returns an explicit
  `may_write` boolean plus, when false, the blocking shapes with both numbers. An architecture review
  found that `compat.unsupported_by()` had no caller and no CLI surface, which matters more than it
  looks: if the framework only publishes schema numbers and leaves the comparison to the app, the
  compatibility rule **is** reimplemented in TypeScript — in the one place where getting it wrong
  means writing a structure the client does not understand. ADR-0011 forbids exactly that for bind,
  preferences and credentials; compatibility is not a special case. Incompatibility exits **1**,
  because a well-formed question with a real negative answer is "findings", the same meaning the code
  already carries for `doctor` and `sync`; malformed client input exits 2, a different failure class
  that must never read as a real "no". A client claiming a shape *higher* than the store's may write —
  a newer client on an older store is the direction that works.
- **The app-facing payload shapes are pinned key by key.** The sweep proved every command emits one
  well-formed document with `ok`; it did not prove the document still has the fields a client reads,
  so dropping `project_id` from `bind --json` passed every check — the exact regression ADR-0011 calls
  breaking. Sixteen commands now have their top-level key set pinned exactly, plus the record shape
  for the five list-shaped ones, because that is what a table in the UI binds to. A failure names what
  was added and what was removed separately and says that the decision is whether the change is
  breaking, not whether to update the expected value.
- **The Homebrew cask now depends on the formula.** The review found the two were independent
  installs, so nothing decided which `devteam` the app invokes — an older CLI writing a newer store is
  precisely the case `compat` exists to detect and the one nothing was preventing. The app must still
  call `devteam compat` before it writes, because a user can upgrade the store from a terminal without
  touching the app.
- **`cred check`'s payload no longer changes shape with the data.** `problems` appeared only when
  there were findings, so a client doing `payload.problems.length` would have worked until the day
  everything was fine. It is now always present, empty list included — `main()`'s exit-1 check is
  truthiness-based, so an empty list still means success. Found by the key-set pins on their first run,
  which is the whole point of having them.
- **`packaging/`** — a Homebrew formula for the CLI, a cask for the app, winget manifests
  (manifestVersion 1.12.0, confirmed against the schema files in `microsoft/winget-cli`
  rather than guessed), `.github/workflows/release.yml` which computes the tarball's
  `sha256` from the artifact rather than carrying a hand-written one, and
  `packaging/README.md` as the operator runbook.

  **None of it is verified, and it is labelled as such rather than presented as working.**
  macOS signing and notarisation need an Apple Developer ID; the Windows installer needs a
  code-signing certificate; a tap needs a published `homebrew-*` repository; winget
  publication is a reviewed pull request to `microsoft/winget-pkgs`; and there is no
  release tarball, so no real `sha256` exists. Placeholders are deliberately impossible to
  mistake for real values, because a plausible-looking fake hash ships without anyone
  noticing: Homebrew carries non-hex strings, and winget carries 64 literal zeros because
  its schema enforces a hex pattern and an unparseable string there would fail for the
  wrong reason. The runbook lists every placeholder and where its real value comes from.

  The formula's install set was verified by running the CLI from only the files it
  installs: the entry point plus the 25 python modules, with no other part of the
  framework present.

**The Electron app itself is not built.** It is M4.3, and it is blocked on signing
credentials the repository owner holds — not on anything in this repository.

### Added — v3 milestone M4.2 (proving the distribution scaffold)

M4.2 shipped the packaging files with nothing checking them: no CI job read
`packaging/` at all, the release workflow's formula rewrite lived inline in YAML where
only a real tag push could ever run it, and the only stated verification was three
commands `packaging/README.md` asked a human to type. This closes the gap between what
that directory looked like and what anything actually asserted about it.

- **`packaging/verify-formula-locally.sh`** — the Homebrew formula has now really been
  installed, **once, on one maintainer's machine**: a recorded run, not a channel. The
  script builds a tarball with `git archive … HEAD` — committed sources, not the working
  tree — in GitHub's tag-archive directory shape, creates a uniquely-named, git-less
  **throwaway tap**, and runs `brew style`, `brew audit --formula`,
  `brew audit --strict --online`, `brew install --build-from-source`, `brew test` and a
  smoke test of the installed binary, tearing down in a trap. The throwaway tap is the
  whole trick: `packaging/README.md` used to record `brew install`/`brew audit` as
  impossible here because no tap exists, and the premise was right but the conclusion
  was not. Homebrew 7 rejects a formula file that is **not inside a tap** (the path form
  itself is fine — this script's own install passes a path), separately disables
  `brew audit <path>` outright, and will not load a formula from an untrusted tap — so
  the script makes a tap, trusts it inside a sandboxed `trust.json`, and removes both.
  Requires Homebrew ≥ 7, checked in preflight. Run on macOS against Homebrew 7.0.6: the
  install block ran unmodified, `brew test` passed, and the installed `devteam` answered
  `path --json` and `version --json` with one `ok: true` document each and created no
  store. It verifies its own teardown — formula uninstalled, tap gone, the real
  `trust.json` and the tracked formula both byte-identical — because a verification
  script that changes the machine and says nothing about it is not one anybody will run
  twice. Two changes it does **not** undo, and says so: formulae Homebrew pulled in
  transitively are reported rather than removed (something else may now depend on them),
  and `brew style`/`brew audit` bootstrap ~100 MB of Homebrew dev gems into
  `Library/Homebrew/vendor/bundle`, which is permanent by design — deleting that tree
  would damage Homebrew's own state. `--keep` skips the **teardown only**; the
  `trust.json` and tracked-formula assertions are read-only and always run. It has a
  release mode (`--tag/--url/--sha256`) for a real released artifact.
- **`brew audit` found three real problems the file had been carrying**, now fixed and
  re-verified clean: `Formula[…].opt_bin` where `formula_opt_bin(…)` is wanted, and two
  `refute_predicate` assertions where `refute_path_exists` is wanted. `brew style` and
  `brew audit --formula` are clean afterwards, as is `brew audit --strict --online`.
  This is the argument for the script in one line — the formula had passed `ruby -c` for
  its whole life and was still wrong in three places.
- **`brew audit --new` is deliberately not run, and its result must not be quoted.** An
  earlier version of this entry claimed it was clean, which is the most misleading thing
  this milestone said. Every new-formula check in Homebrew 7's `FormulaAuditor` is gated
  on the core tap — the four git-forge notability checks reach it through
  `get_repo_data`'s `return unless @core_tap` (`formula_auditor.rb:858`), the rest
  directly — so on a private-tap formula `--new` is byte-identical to
  `--strict --online` and reports nothing about homebrew-core eligibility. And it would
  not pass if it were reached: `SharedAudits.github("Dev-Toolbelt", "dev-team-agents")`
  called directly returns `GitHub repository not notable enough (<30 forks, <30 watchers
  and <75 stars)`. So the stage is gone, replaced by `audit-strict`, which runs the two
  flags `--new` degrades to under their own name — and `--online` does buy real coverage
  in release mode, where the url is a live GitHub artifact. A stage whose "clean" means
  "the checks did not run" reads as an endorsement nobody earned.
- **The python dependency had already drifted, and the drift is now reported rather than
  remembered.** The formula declared `python@3.12` while homebrew-core's `python3` had
  moved to `python@3.14`, so every installer would have pulled a second, older python
  (~68 MB) for devteam alone. It is now `python@3.14`, and the version appears in exactly
  **one** place: `install` reads it back off the declared dependency instead of writing
  the interpreter basename out a second time, which is how the old pair got to disagree
  unnoticed. `verify-formula-locally.sh` parses that line, resolves
  `brew info --json=v2 python3`, and prints the two side by side on every run. The
  runbook listed "check this by hand before publishing" as a manual step; it no longer
  does.
- **`tests/test_packaging.py`** (12 tests) — the CI-portable half of the same question.
  It parses the formula's own `install` block to derive what the formula stages, so it
  cannot drift from it, stages exactly that, applies the `inreplace` shebang rewrite, and
  runs the CLI out of the staged tree through `subprocess` only — importing the `devteam`
  package would put the repository's `scripts/lib` on `sys.path` and quietly satisfy an
  import the payload is missing. Its bound is documented in the module: only the
  `.install` lines are read, so a later `rm_f` or `mv` in the same block is invisible and
  nothing here proves the block does not *subtract* from the payload. This
  **deliberately overlaps** the script above, and `packaging/README.md` documents it as
  two layers rather than duplication: the test runs on Linux wherever CI runs — every
  pull request and every push to `main`/tags, which is what `ci.yml`'s trigger covers,
  not "every push" — while the script is the real thing and needs `brew` on PATH.
  Neither can replace the other. The two are also not symmetrical about what they derive
  from the formula: the test derives the whole payload, the script derives only the
  python dependency and hardcodes the layout paths it asserts afterwards.
- **The release workflow's formula rewrite is out of the YAML.**
  `.github/scripts/release/bump-homebrew-formula.sh` holds what used to be two inline
  `run:` blocks, and `tests/test_release_bump.py` (23 tests) drives the real script
  against copies of the real formula: placeholder bump, idempotence, re-bumping an
  already-released formula, malformed tags and digests refused, a repo name carrying a
  regex metacharacter unable to match a different repo, and every untouched line asserted
  byte-identical. Inline it could only ever run by pushing a tag, so the case it was
  written for — a formula already carrying a *previous* release's tag and digest — was the
  least likely of all to be right. The write is now staged to a sibling temp file and
  renamed into place only after verification passes, so a failed run leaves the formula
  byte-identical instead of half-rewritten. Two further defects the extraction exposed
  are fixed: the url verification is now **repo-qualified** — it matches the whole
  `url "https://github.com/<repo>/archive/refs/tags/<tag>.tar.gz"` line, not the tag
  fragment, so a wrong `--repo` can no longer write this release's digest into a formula
  whose url already carried the requested tag and exit 0 — and a formula in which more
  than one `url "…"` or `sha256 "…"` would be rewritten is **refused** rather than
  rewritten on a guess about which digest is the stable one. A `bottle do` block still
  bumps correctly: its digests are keyword arguments and carry no `sha256 "` for the
  anchor to match. The two `-w` writability checks are diagnostics, not gates — `-w` sees
  neither an ACL nor a read-only mount — so `mktemp` keeps its own failure path.
- **`release.yml` gained a `macos-latest` job.** The bump job uploads the rewritten
  formula as an artifact; this job downloads it and asserts its `url` and `sha256` equal
  the digest that job computed, that the url ends in the right tag, and that **nothing
  else in the file changed** (both files normalised on those two values and diffed —
  which is exactly what the rewrite's own after-the-fact grep cannot see). It then runs
  `verify-formula-locally.sh` against the real released tarball and that digest, passed
  between the jobs as an output rather than re-downloaded. **It is not a gate**, and its
  own `RESIDUAL` block says so: the PR is opened by the bump job's last step, so it is
  already open while this job runs, and no branch rule marks the check required — a red
  check informs whoever merges. **Never executed.** No tag has been pushed since the
  workflow was added, and the Actions run remains the untested part: the tag-validation
  step, codeload timing and its retry loop, the PR creation, the artifact hand-off and the
  digest passed between jobs.
- **`packaging/` has a CI gate at all** — `.github/scripts/ci/04-packaging.sh` plus a
  `packaging` job in `ci.yml`, which runs on every pull request and every push to
  `main`/tags. (Not "every push": `ci.yml` scopes `push` to `main` and tags, so a branch
  with no open PR gets no CI at all — the workflow's own header states that trade-off.)
  `ruby -c` on both formulas; and for the winget manifests: YAML parse, classification by
  the **declared** `ManifestType` rather than the filename — which cannot distinguish
  `defaultLocale` from an additional `locale` manifest, and used to report a spec-correct
  extra locale file as six findings, all six wrong — the filename then checked against
  that type, the required-field set per type, no two manifests declaring the same
  `PackageLocale`, agreement of
  `PackageIdentifier`/`PackageVersion`/`ManifestVersion`, the version-**directory** name
  matching `PackageVersion`, digest format, and `InstallerUrl` ↔ version agreement that
  refuses a half-done bump in either direction. That last cluster exists for one
  documented edit: a version bump lands in four places by hand, coordinated by nothing.
  The `InstallerUrl` origin is checked unconditionally against a prefix **derived from**
  `scripts/install.sh`'s own `GITHUB_OWNER`/`GITHUB_REPO` — a file outside `packaging/`,
  so the edit that redirects the URLs cannot move the goalpost with them — and the tag is
  parsed out of the URL and compared for exact equality, not substring-matched, so
  `v1.0.0-rc1` no longer satisfies `1.0.0`. A 64-zero `InstallerSha256` **fails** once the
  version and the url tag are both real, with no manual promotion needed. A missing `ruby`
  or an unimportable `pyyaml` is exit 2, not a skip. Two advisories fire today and are
  meant to — the Homebrew placeholder is still in place and winget is still at the
  `0.0.0`/`vX.Y.Z` scaffold — anchored on the `url`/`sha256` **directives** rather than a
  whole-file grep, so they stop firing once real values land instead of matching the
  formulas' own explanatory prose forever. The promotion condition for each is recorded in
  the script.
- **`packaging/` and `.github/scripts/` are shellchecked at all.** `01-lint.sh`'s target
  set is now `scripts helpers .github/scripts packaging` — 67 `*.sh` files, up from 55.
  Neither directory was linted by any gate before, which means
  `verify-formula-locally.sh`, `04-packaging.sh` and `bump-homebrew-formula.sh` were all
  written unchecked.
- **`packaging/README.md` now separates what is proven from what is not, row by row**, and
  each proven row names the test or the recorded run that asserts it. The same split is
  re-marked in `docs/specs/v4-app-and-distribution.md`, whose `[MET]` legend now
  distinguishes a test that passes in CI from a recorded run on a maintainer's machine —
  this milestone produced the first criterion only the latter can assert.
- **A new section records the Windows installer shape without deciding it.**
  `DevToolbelt.Devteam.installer.yaml`'s `InstallerType: exe` stays an honest placeholder;
  replacing it with an unverified choice would be worse. Instead the runbook states three
  candidates — a signed `.exe`, `zip` + `NestedInstallerType: portable` around a built
  `devteam.exe`, and the same nest around the python sources plus a launcher with a
  `Dependencies.PackageDependencies` entry for python — and the exact test that
  discriminates each, so whoever has a Windows machine settles it in one sitting. The
  enums, the `NestedInstallerFiles` fields and the two `PackageDependencies` levels were
  read from `microsoft/winget-cli`'s v1.12.0 installer schema, cited in place. The open
  question between the last two is whether a `portable` nest accepts a non-`.exe` file
  such as a `.cmd` launcher: the schema does not constrain it, Microsoft's manifest
  documentation does not address it, and only `winget validate` and
  `winget install --manifest` on Windows answer it. Two bounding constraints from that
  same documentation are recorded with it — winget manifests support neither anchors,
  complex keys nor sets, and winget-pkgs requires that every tool support a silent install.

**Still unproven, and labelled as such:** no `homebrew-devteam` tap hosts the formula and
no release tarball has been installed from one — the one recorded `brew install` used
`git archive … HEAD`, not GitHub's codeload bytes; `release.yml` has never run; no Windows
installer has been built, so `winget validate` has never seen these manifests; and
`devteam-app.rb` has no artifact, so `brew audit --cask` has never been attempted. Be
precise about that last one: the missing `.dmg` blocks the install, the digest and the
codesign/notarisation checks, and nothing else. Static checking of the cask is not blocked
and is **not clean** — `brew style` reports four cask-cop findings today
(`Cask/StanzaOrder` ×2, `Cask/StanzaGrouping`, `Cask/ArrayAlphabetization`), none of them
fixed, recorded as a known state in `packaging/README.md`. Signing, notarisation, the tap
repository and the winget pull request remain blocked on accounts and third-party review
the repository owner holds.

### Added — the client write gate (M4, after M4.2)

`devteam compat` answered "may this client write?" and nothing made the answer binding — the gap
`docs/specs/v4-app-and-distribution.md` recorded as *"nothing on the framework side refuses a client
that never asks"*. Half of that sentence is now closed and the other half is closed **by decision**.
Decided in ADR-0014, which narrows ADR-0011 without touching its Decision; reference in
`CLAUDE-md/cli.md` § *The client write gate*.

- **A caller can declare what it understands, and is held to it.** `--client-schemas <PATH>` is global
  — accepted before or after the subcommand, like `--json` — and `DEVTEAM_CLIENT_SCHEMAS` names the
  same file in the environment, because a client invokes many commands per session and exporting once
  is the difference between a gate that is honoured and a gate that is honoured on the calls somebody
  remembered. **The flag wins over the variable**: the flag is on the invocation in front of you, the
  variable is ambient and inherited and the thing most likely to be stale. An empty or whitespace-only
  variable is treated as *unset*, not as an empty declaration — `export DEVTEAM_CLIENT_SCHEMAS=` is a
  shell saying "no value", and reading it as `{}` would refuse every write in that session with a
  message naming a file called `""`.
- **A declared client is refused every mutating command it cannot understand, at exit 4.** Not 1:
  `devteam compat`'s exit 1 is a *finding* — the question ran and answered — while a refused write ran
  nothing, and exit 1 in this CLI always means "ran and reported a problem it did not fix". The gate
  runs in `cli.main` after the parse and **before `store.adopt_machine_layout()`**, which is itself a
  store mutation, so a refusal leaves the store byte-identical — asserted by content digest of every
  path, not by name, because a gate that refused *after* rewriting the registry would be invisible to a
  listing. `details` carries `{command, declared_by, declaration_source, client_schemas, store_schemas,
  unsupported, may_write}` so a client branches on data rather than on the wording of a sentence, and
  `declared_by` names the seam actually used — a client whose wrapper three layers up exported the
  variable is told about the variable, not about a flag it never passed. Those seven keys are pinned **in
  both directions**, with every value asserted and not only the names: the spec had marked that clause met
  on all seven while three of them — `command`, `declaration_source`, `client_schemas` — were asserted by no
  test at all, and nothing held the key set either way. The gate's *position* is asserted too, on a
  fabricated pre-split store and across the whole of `compat.MUTATING`; before that fixture existed, moving
  the gate block below `adopt_machine_layout()` left every test in the file green.
- **A malformed declaration is exit 2, never silence.** A missing file, text that is not JSON, JSON
  that is not an object, a non-integer claim (including a boolean, which subclasses `int` in python), a
  file that is not decodable as UTF-8, and input nested too deeply for the JSON parser are each a usage
  error naming **the seam and the path** — `--client-schemas …`, `--client-file …` or
  `DEVTEAM_CLIENT_SCHEMAS …`, because a client whose wrapper exported the variable three layers up has to
  be told which seam is at fault rather than handed a path it never typed. Treating a corrupt declaration
  as no declaration is the fail-open case the gate exists to avoid. The last two cases are the ones that
  bite: `json.loads` raises `RecursionError` and `Path.read_text` raises `UnicodeDecodeError`, neither an
  `OSError` nor a `JSONDecodeError`, so both used to escape to `cli.main`'s catch-all — exit 3 with
  *"unexpected …"*, and under `--json` a traceback with an empty stdout, which a client branching on `$?`
  reads as an environment problem rather than as its own malformed question. Exactly one document goes out
  now, on every seam and on `devteam compat` itself.
- **`--client-schemas ""` is exit 2, not the anonymous path.** The empty **variable** still means unset —
  a shell cannot say "no value" any other way — but an empty **flag** is a caller that passed a value and
  got it wrong, almost always `--client-schemas "$SCHEMAS"` with `SCHEMAS` unset, the ordinary idiom a
  client wrapper has. A truthiness test on the flag let that fall through to the variable and resolve to
  "no declaration": the ungated path, and precisely the fail-open the seam's own docstring forbids. The
  asymmetry is asserted in both directions, including against `compat.client_declaration` in-process so it
  is pinned as a rule rather than only as an exit code, and asserted not to fall through to a *compatible*
  exported variable — which is how the mistake would have hidden behind an unrelated declaration.
- **The one-time pre-ADR-0013 layout relocation is not performed on an incompatible client's behalf, and
  one read-only command is refused at exit 3 instead of answering wrong.**
  `store.adopt_machine_layout()` rewrites `registry` and `bind_manifest` — the exact shapes such a caller
  just declared it cannot read — so it is suppressed; a terminal invocation, any anonymous caller and any
  *compatible* declaration still perform it, so no store is stranded. With the move skipped a read-only
  command answers against the layout on disk, which every one of them does correctly **except
  `devteam list`**: `paths.registry_file()` resolves only the post-split path, so `list` read no registry
  at all and reported every bound project as unbound — exit 0, `projects: []`, no error anywhere, the same
  silent failure as the stranded `state-dir` pointer that made `state_get` return an empty string for every
  key. `compat.NEEDS_MACHINE_LAYOUT` names it and nothing else, and the membership was **measured**: every
  read-only leaf run twice under the same declaration, once on each layout, with the refused set asserted
  *equal* to the table, so a command that starts reading a machine-local record fails the sweep instead of
  quietly joining the wrong side. The refusal is exit **3**, not 4 — the caller is entitled to read, and
  what is not ready is the environment, whose repair is the write the caller cannot accept — and it carries
  the refusal's seven `details` keys plus `machine_layout_pending: true`. Its hint names the fix that needs
  no client upgrade (run any command from a terminal with no declaration), and the three escape hatches that
  hint offers — `compat`, `version`, `path` — are asserted to answer on the un-relocated store.
- **All 35 parser leaves are classified** — 19 mutating, 16 read-only — in `compat.MUTATING` /
  `compat.READ_ONLY`, keyed by the same path tuples the contract sweep's discovery walk produces, with
  the reason beside every entry. `compat.is_mutating()` **fails closed**: a command in neither table
  counts as mutating, so forgetting to classify a new one cannot open a hole. Six entries are judgment
  calls, and five of them say so in the table: `cred get` is read-only (its audit line is the framework's
  own record, not one of the declared shapes — gating it would turn a write gate into a read denial and
  replace its documented `--json` exit-2 refusal with an exit 4), `doctor` is mutating (it repairs
  pointers and can reassign identity), `export` is mutating (it creates a restorable archive of shapes
  the client just said it cannot read), and `store gc`/`migrate` are mutating by what the command can do
  rather than by which flag one invocation passed. The sixth, `upgrade`, is mutating for that same
  per-command reason and is the one entry that does **not** record it — its reason reads only
  "relocates this project's memory into the store", although like the other two it previews without
  `--apply`.
- **No read-only command is refused as a write**, `compat` included. ADR-0011's rule is that an
  incompatible client *degrades to read-only*, so read-only is precisely what must keep working — a
  client a version behind can still read a credential value, and can still ask how far behind it is. The
  one exception, `devteam list` on a store that has not been relocated, is described above and is an exit-3
  environment refusal rather than a write denial: a wrong read is not a degraded read.
- **A caller that declares nothing keeps its full write access — deliberately.** No detection, no
  warning, no log entry, no flag needed by any write. An anonymous invocation is byte-for-byte a human
  at a terminal, and the human's CLI is the one thing this gate may not touch; identification is also
  not authentication, so a mandatory flag would guard only against the well-behaved client. This is why
  the gate **narrows** ADR-0011's rejected `--client-schemas` alternative instead of reversing it: that
  row rejected refusing a client that has *not* declared, and this refuses one that *has*. ADR-0014 § 3
  records the boundary and the two conditions that would justify reopening it.
- **`tests/test_client_gate.py`** — 52 tests (suite 396). The mutating sweep is driven from the classification
  rather than from a list in the test, so a command added tomorrow is covered the moment it is
  classified; the completeness check walks the real parser and fails on an unclassified leaf, a leaf in
  both tables, and an entry naming a command that no longer exists. The two most destructive commands
  are deliberately included with arguments that make a *broken* gate harmless (`update --ref
  not-a-version` fails ref validation before the first network call; `uninstall --purge` without
  `--yes` is refused by the command itself), because excluding them would leave the gate unproven
  exactly where it matters most.
- **ADR-0014 also decides two questions ADR-0011 left open.** `store_schemas()` is the **normative**
  compatibility statement and `min_app_version` is confined to a kill switch for a released app version
  that writes wrongly for a reason no shape number can express; `minFrameworkVersion` on the app side
  is advisory, since no framework code reads it and none is planned. And `json_contract` now has a
  deprecation policy: what obliges a bump, what explicitly does not (adding a key, a command or a flag;
  any human-mode output; the wording of an `error` or `hint`), one live value at a time, and a
  departing key marked in the payload it appears in for one full release before removal. The `deprecated`
  marker is **specified and not built** — there is nothing to deprecate at `json_contract: 1`, and the
  first deprecation implements it.

**Three claims in ADR-0011's own Risks table were not made stale by this work — they were false when
that table was written.** The amendment first said "now stale", which flatters the error. Every
contradicting artifact already existed at `ed87507`, the commit that wrote the rows:
`AppFacingKeySetContractTest` (`95fa346`), `cmd_compat()` calling `compat.unsupported_by()`
(`4818176`), and the cask's `depends_on formula: "devteam"` (`06fd509`) — all three ancestors of it. The
statements are now corrected as *false-when-written*, and counted as three across **two** rows. Also
struck: the claim that ADR-0011's *"Revisit when the app ships and 'which CLI does the app invoke' is
decided"* condition was "met by half". It is met in neither half — the app has not shipped, and
`depends_on formula:` guarantees the formula is *installed*, not which binary the app invokes, which is
what the cask's own comment means by "answerable". That line also predates the condition and nothing in
this change touched `packaging/`. The gate was built ahead of the condition deliberately, and the ADRs
now say so instead of borrowing credit for a dependency somebody else added.

### Added — v3 milestone M4.3 (the desktop client's first slice, and a JS gate to hold it)

M4.3 was the milestone every earlier entry deferred: `packaging/homebrew/devteam-app.rb` was a cask
for an app that did not exist, ADR-0011's channel table had an empty "app" column, and
`docs/specs/v4-app-and-distribution.md` marked the whole scenario `[UNBUILT]`. The client now exists
in source. **It ships to nobody, and that half has not changed** — the build is unsigned by
configuration, no release carries it, and `KEEP_ROOT` keeps `app/` out of every installed project.

- **`app/` — an Electron client that is a pure client of the CLI.** TypeScript, Vite, React,
  shadcn/ui and Tailwind v4, decided in **ADR-0015** (the stack, where the source lives, which
  process may spawn, which `devteam` is invoked, and what happens when none is found). **Zero
  runtime dependencies**: `dependencies` in `app/package.json` is empty, the renderer is bundled by
  Vite, and the main process imports only node builtins plus `electron`, so no `node_modules` tree
  is packaged.
- **The CLI is resolved, never bundled.** `app/src/cli/resolve.ts` tries an explicit path
  (`DEVTEAM_CLI_PATH`, then the app's settings file), then `PATH` in the shell's own order, then
  Homebrew's `bin` — the Finder-launch case, where a GUI app inherits no login shell's `PATH`. A
  candidate is accepted only if **running** `version --json` returns a conforming document carrying
  a `compat` block, so a different program named `devteam` is rejected at resolution rather than on
  every screen. There is no fallback binary: a bundled older CLI writing a newer store is the
  failure ADR-0011's second Risks row names.
- **Every invocation is declared, so ADR-0014's write gate binds this client.** The declaration is
  the app's **own frozen constant** (`APP_STORE_SCHEMAS`), never derived from a store — deriving it
  would compare the store's numbers with themselves and pass always. The main process attaches
  `--client-schemas` in one place, so no operation can omit it; the handshake declares the same
  constant inline on `devteam compat --client`, which cannot be a stale file. An incompatible answer
  is **exit 1, a verdict** rather than a failure, `may_write` is read and never inferred from
  `unsupported`, and the plain-language summary names each shape the app does not understand.
- **The renderer can ask for a screen, never a command.** `contextBridge` exposes named operations
  only; every argument vector is built in the main process from a closed `ALLOWED_COMMANDS` list
  (`version`, `compat`, `list`, `catalog` bare and its three kinds, `catalog show`, `doctor`), spawn
  is argv-array with `shell: false` stated explicitly, and a catalog name beginning with `-` is
  refused before it can be read as a flag.
- **The slice is not read-only, and says so instead of relabelling the command.** `devteam doctor`
  is in `compat.MUTATING` because it repairs what it finds, so the app carries it in a separate
  `GATED_COMMANDS` constant rather than filing it under read-only; `--reassign-identity` is never
  passed (asserted against the source), the declaration makes the framework refuse the call at exit
  4 when the store is ahead, and the UI header says **"no write actions"** rather than "read-only".
  ADR-0015 § 8 claimed the slice was read-only; its own amendment now corrects that, and records the
  distinction it turns on: the classification belongs to the **command**, not to the invocation.
- **`cred` is unreachable, not special-cased.** ADR-0010 keeps values out of any client, and the app
  never calls `cred get` — a test asserts no allowed command so much as starts with `cred`, so no
  secret can enter the process by any route the app has.
- **103 tests (102 passing, 1 skipped) under `app/test/`**, including `real-cli.test.ts`, which drives
  the **real** `scripts/cli/devteam` with `DEVTEAM_HOME` in a temp directory: the app's constant
  matches `store_schemas()` exactly, a declaration one behind is refused on a mutating command at
  exit 4 before anything on disk changes, and a final test asserts every read-only command leaves
  that directory **empty**. A fake proves the parser handles the shapes it was told about; only the
  real CLI proves the shapes were described correctly.
- **`.github/scripts/ci/05-app.sh` and the `app` job — the JavaScript gate this repository had
  none of.** ADR-0009's precedent applied to a second language: the gate lands in the same change as
  the language, not after it. Preflight (missing `app/` is a **failure**, not a skip), the node
  version proven against the single pin in `app/.nvmrc` and against `engines.node`, the
  typecheck/lint/test script contract asserted before the scripts are called, `npm ci` from the
  committed lockfile, and a **non-vacuity** check on the suite: test files must exist on disk, the
  `test` script must not carry `--passWithNoTests`, and the runner must report a positive count. No
  `app/**` path filter, deliberately — a change to `scripts/lib/devteam/` must exercise the only
  consumer of the `--json` contract. No build step: a gate that produces an unsigned `.dmg` is
  shipping, not checking.
- **`app/electron-builder.yml` — one artifact shape, unsigned and announced as such.** A universal
  `dev-team-agents.app` inside `dev-team-agents-<version>.dmg`, matching what the cask expects.
  `mac.identity: null` and `mac.notarize: false`, `CODE_SIGNED = false` as a greppable source
  constant, a loud banner at build time, on startup and in the UI — because a `.dmg` that looks
  shippable and is not is worse than no `.dmg`. No `win` block: adding one would imply a Windows
  packaging shape ADR-0011 still records as undecided.
- **M4.3 adversarial review: 14 findings fixed, 29 new tests, 73 → 102 passing.** An independent review
  of the M4.3 slice returned 14 findings, all now fixed. The test suite grew from 73 to 102 passing
  tests, covering CLI resolution order, invocation layer, declaration integrity, handshake accuracy,
  degradation on incompatibility, gated command behavior, and allow-list enforcement. Included in the
  fixes: Windows platform support in CLI resolution (winget's shim directories now searched), environment
  variable name and precedence corrected in ADR-0015 (now `DEVTEAM_CLI_PATH` before settings file),
  allow-list enforcement at spawn boundary rather than dead data, missing `cwd` required on every catalog
  call, `path_exists` reported as unknown rather than false when unresolved, declaration write failure
  now refuses mutating commands, application data directory collision resolved (`userData` now
  `<appData>/<name>-app`), exit-1 error document corrected, `setWindowOpenHandler` denies all external
  URLs, request filter narrowed to match stated rule, handshake result fabrication removed, stdout capped
  at 32MB, and Tailwind v4 source directive added for component directory (`@source '../components'`).

### Fixed — packaging, measured against the build that now exists

- **The cask's macOS floor was wrong in the dangerous direction.**
  `packaging/homebrew/devteam-app.rb` carried `depends_on macos: ">= :big_sur"` under a comment
  calling it "a guess, not a measured value". Measured: the pinned Electron's
  `Electron.app/Contents/Info.plist` declares `LSMinimumSystemVersion` **12.0**, so Electron 39 does
  not launch on Big Sur at all, and `">= :big_sur"` licensed `brew install` on a system where the app
  cannot start — which a user experiences as the app being broken rather than as unsupported. Now
  `">= :monterey"`, mirrored by `mac.minimumSystemVersion: '12.0'` in the build config, and recorded
  as a **per-release check**: the floor moves with every Electron major and nothing enforces the pair.
- **The cask's bundle id and app name stopped being placeholders.** Both are now read from
  `app/electron-builder.yml` (`appId`, `productName`) rather than guessed from an `Info.plist` that
  did not exist.
- **The cask's `version` and `app/package.json`'s `version` are one value in two files, and the
  coupling is now written down.** `dmg.artifactName: ${productName}-${version}.dmg` derives the dmg
  filename from the package's version while the cask's `url` derives the same filename from the
  cask's, so a release whose two strings differ downloads a filename nothing produced. Neither file
  is authoritative: **the `app-v*` git tag is**, per `packaging/README.md` § Version source of truth,
  and a build step must stamp the package from it. That step does not exist, so the two values are
  deliberately left disagreeing (`0.0.0` vs `0.0.0-unreleased`) rather than reconciled by hand into a
  matching pair that still describes no artifact.
- **`packaging/README.md` no longer says the app does not exist**, and is precise about what replaced
  that: a build exists and is unsigned; what is absent is a signed, notarised artifact at a real
  version. Its prerequisites, placeholder table and "what is unverified, and exactly why" table are
  updated row by row, including three new rows — whether the dmg filename the cask builds is the one
  the build produces, and the fact that **winget has no app manifest at all** while ADR-0011's channel
  table promises winget for the app as well as the CLI.
- **ADR-0011 and ADR-0014 gained forward references to ADR-0015**, as amendments appended after their
  existing ones; both files are additive-only, with no Decision body or Risks row altered. ADR-0011's
  "settle which CLI the app calls before it ships" instruction is recorded as **decided** (ADR-0015 § 5,
  implemented and asserted) with its residual unchanged, because the app still has not shipped;
  ADR-0014 § 3's reopening condition is recorded as **still unmet in both halves**, with the note that
  the honest declaring client it was narrowed to now exists and exercises the gate.
- **`docs/specs/v4-app-and-distribution.md` marks M4.3 `[PARTLY MET]`** — a fourth mark added to its
  legend, because `[MET]` and `[UNBUILT]` were both false in opposite directions. Every clause of the
  scenario carries its own verdict and the test that earns it; "renders the result", the absence of a
  bind rule or preference merge, the `cred get` special case and "every capability remains reachable
  from the CLI alone" are explicitly **not** moved. The scenario as a whole stays unmet: the client
  ships to nobody.

### Changed — as a consequence of the shared parser
- **Error-message wording inside `devteam compat` changed, and nothing else did.** `--client` and
  `--client-file` now go through the same parser as the new seam
  (`compat.parse_client_schemas` / `compat.load_client_schemas`), so every rejection names *which
  source* was at fault instead of saying "client" generically:

  | Case | Before | After |
  |------|--------|-------|
  | `--client '{oops'` | `client schemas are not valid JSON: …` | `--client is not valid JSON: …` |
  | `--client '[1,2]'` | `client_schemas must be a mapping of shape name to integer` | `--client is not a JSON object: got list` |
  | `--client '{"project":"1"}'` | `client value for 'project' is not an integer: '1'` | `--client: the value for 'project' is not an integer: '1'` |
  | `--client-file /nope.json` | `--client-file /nope.json could not be read: …` | unchanged — the seam attribution was briefly lost when the readers were merged, and is restored |

  The `hint:` lines moved with them (they no longer example `--client` specifically, because the same
  text now also serves the file and the environment variable). **No payload key and no output channel
  changed**, and every case in the table above was and remains exit 2 with the text in `error`. One
  parser was the point: two would have been free to disagree about what a valid declaration is, and the
  disagreement would surface as one seam accepting a file the other refuses. Per ADR-0014 § 2 none of the
  table obliges a `json_contract` bump — a client branches on `exit_code`, never on message text, and the
  flag, the variable and the refusal's `details` are additive.
- **`devteam compat --client '[]'` now carries a `hint`.** It used to re-wrap a `TypeError` from
  `unsupported_by` as `UsageError(str(exc))` with none, which made it the one malformed-declaration message
  that told the caller nothing about how to fix it — on the surface whose entire job is telling a client what
  to correct. The addition is kept deliberately, and `tests/test_client_gate.py` records the decision beside
  the assertion so the next reader finds the reasoning rather than the diff: `hint` is a *conditional* key of
  the error envelope, emitted by `errors.DevteamError.payload()` only when set, so its presence already
  varied between two errors of this same command, and `AppFacingKeySetContractTest` pins success payloads
  only. ADR-0014 § 2 now states the general rule rather than leaving it as a one-off — a conditional `hint`
  appearing on a path that did not set it is the *"adding a key"* case and is free.

### JSON contract

Written under this fixed heading because ADR-0014 § 2 step 3 requires it whenever an output shape or an
exit code moves, whether or not the contract number moves with it.

- **Contract version: `1` → `1` (unchanged).** No payload key was added, removed, renamed or retyped.
- **One exit code corrected.** `devteam compat --client-file <file that is not valid UTF-8 | input nested
  too deeply for the JSON parser>` moved from exit **3** to exit **2**. Read against § 2's *"changing which
  exit code an existing outcome uses"* clause this is a contract break, and it is recorded that way rather
  than left implicit. Two facts are why the number does not move, and both are now written into § 2 so the
  next occurrence is not re-argued: the old exit 3 was a **crash** reaching the caller through
  `cli.main`'s catch-all as *"unexpected `UnicodeDecodeError` / `RecursionError`"*, not a decided outcome —
  and a rule that protects a crash is not protecting a contract; and **the CLI has never been released** —
  `scripts/cli/devteam` does not exist at `v2.48.0`, the latest tag, so `json_contract: 1` has never
  reached a client and there is no prior value for a bump to distinguish it from.
- **Not exit-code changes.** `--client-schemas ""` at exit 2 and `devteam list` at exit 3 look like moved
  codes and are not: `--client-schemas` and everything reached through it are new in this same unreleased
  change set, so they replace no released behaviour.
- **Additive, per § 2's "does not oblige a bump" list.** The global `--client-schemas` flag and the
  `DEVTEAM_CLIENT_SCHEMAS` variable; the refusal's seven `details` keys; `machine_layout_pending` on the
  exit-3 refusal's `details`; a `hint` on `devteam compat --client '[]'`. Every error-message rewording in
  the section above.
- **Commands affected:** `compat` (error documents), and every command via the new global flag. No
  success payload changed, and the 16 key sets pinned by
  `tests/test_json_contract.py::AppFacingKeySetContractTest` are unchanged.
- **No deprecation window opens or closes.** Nothing emits a `deprecated` list; there is nothing to
  deprecate at `json_contract: 1`.

### Changed
- **37 markdown references now read the projection**, not the v2 source file. The five documents that
  describe the *source* layer — the canonical `user-preferences` skill, first-time setup, both
  health-check references and `CLAUDE-md/preferences.md` — keep naming `user-data/preferences.json`,
  because that is what they are about. `skills/shared/user-preferences/SKILL.md` now states the read
  path, the one-level fallback for an unbound project, and that writes go through `devteam prefs set`.

### Fixed — independent of the split

- **A clean local lint and a red CI on the same commit.** `01-lint.sh` runs the identical
  shellcheck command in both places, but nothing pins the version: CI uses whatever the runner
  image ships and a contributor uses whatever their machine has. Traced to shellcheck 0.11.0 no
  longer emitting an SC2317 "unreachable" false positive that the runner's older build still
  does — for a function invoked by an `EXIT` trap, which shellcheck cannot see is called. The
  three findings are fixed at the source rather than silenced: the trap-invoked function's
  directive now covers the check reported from the other side, and two `A && B || C` chains are
  grouped so the shell reads what they mean — `C` was reachable when `A` succeeded and `B`
  failed, which is not if-then-else. The gate now prints the shellcheck version, because the
  next divergence should cost one look at the log instead of a bisect.

  **Now pinned.** `.github/shellcheck.pin` is the single source of truth for the version and
  its per-architecture sha256; CI installs exactly that release and verifies the hash before
  running the binary, because this repository already refuses an unverified download in
  `scripts/lib/installer-fetch.sh` and a CI step executing whatever the network returned would
  contradict that for no reason. The install step then asserts the version now on `PATH` is the
  pinned one, since `install`ing to `/usr/local/bin` only wins if it precedes the image's copy.
  `01-lint.sh` reads the version from the same file and warns when a contributor's differs,
  naming the direction that actually bites: a **newer** shellcheck finds fewer things, so it
  hands you a green CI will not honour. That warning is advisory, not blocking — CI is pinned so
  it can only fire locally, and refusing to lint at all because someone is a minor version
  behind trades a real check for a version complaint.

  Pinned **forward** to 0.11.0 rather than back to the runner image's 0.9.0: pinning to the old
  default would enshrine the false positive that started this, and 0.11.0 is what a contributor
  on a current machine already has, so the pin moves CI to meet developers instead of the
  reverse.

- **The mandated duplicate-ADR check could never find an ADR.**
  `skills/shared/adr/SKILL.md` § Check Before Creating told the reader to list existing titles with
  `grep -h '^# ' docs/development/adrs/adr-*.md`. No file in that directory has ever matched that
  pattern — `new-adr.sh` emits `NNNN-slug.md` — so the check returned an empty list every time it ran,
  which is precisely the failure mode that produces a second ADR for a decision that already has one.
  The skill no longer carries a glob at all: `scripts/new-adr.sh --list` is a new mode that prints the
  titles and creates nothing, and the script is the one place that knows both naming schemes. The
  skill also claimed the script creates `adr-NNN-title.md`, which it stopped doing.
- **The ADR-gap safety net warned at the session that had just added an ADR.**
  `scripts/hooks/stop/03e-adr-gap-check.sh` recognised "an ADR was already added, nothing to warn" by
  matching `adrs/adr-[0-9]+.*\.md$` against the touched paths. Since no real filename carries the
  `adr-` prefix, that escape hatch could never fire, so the heuristic aimed a false positive at
  whoever had just done the right thing. The prefix is now optional in the pattern, and the comment
  points at `new-adr.sh`'s `adr_files` as the owner of the scheme list.
- **The two naming schemes were spelled out three times**, and the third copy was the stale one. They
  now have a single definition inside `new-adr.sh` (`adr_files`), used by the title listing, the
  number scan and `--list` alike.

- **The two telemetry hooks wrote into the shared, versioned core store.**
  `scripts/hooks/pre-tool-use/02b-telemetry.sh` and `scripts/hooks/stop/05-telemetry.sh` derived the
  project root by counting `..` hops from `SCRIPT_DIR`, which assumes the flat v2 vendored layout. The
  default v3 bind modes (`link` on macOS/Linux, `copy` on Windows) insert a `core/` segment, so the
  count landed one level short at `.dev-team-agents/core/user-data`. `cd`+`pwd` keeps that logical
  path, but an actual write follows the symlink — verified: it resolves to
  `<store>/core/versions/<version>/user-data/`. Every bound project on the machine would have written
  its `telemetry-queue.json` and `state.json` into one shared directory inside the tree `devteam
  update` replaces wholesale and `store gc` can remove. Only the opt-in `vendored` mode, which has no
  `core/` indirection, happened to work. Both hooks now resolve the root via `git rev-parse
  --git-common-dir` like every other hook. Root cause predates the ADR-0013 split and is unrelated to
  it; `pre-tool-use/02-graphify-hint.sh` was never affected because it already resolved via git.

### Fixed — M2.1 review round

A five-agent review of the split (backend, security, architecture, tests, docs) returned 28 findings.
Two were CRITICAL and both are closed.

- **`devteam import` extracted a hostile archive unchecked on the declared python floor.**
  `store.py` had its own member loop that validated `member.name` and stopped there, then relied on
  `extractall(..., filter="data")` with an `except TypeError` fallback. `filter=` does not exist on
  python 3.9 — the interpreter the CLI is *required* to support, and the system python on macOS — so
  the fallback extracted with `extractall`'s `fully_trusted` default and nothing ever inspected
  `member.linkname`. A symlink member with an absolute target, or a hardlink whose target climbed
  out, was a write outside the store and a read-any-file-then-exfiltrate chain. `update.py` already
  had the correct validator; the duplicate loop is how it went unchecked. Both paths now share
  `update.safe_members`, promoted from `_safe_members` because an underscore invites a third weaker
  copy.
- **The store relocation stranded every layout-2 project's state pointer.** Moving `state.json` into
  the machine subtree without rewriting `.dev-team-agents/state-dir` made `state_get` return an
  empty string for **every** key — installed version, session id, session head, health-check marker,
  update-check throttle — with no error anywhere. The relocation now rewrites both pointers for every
  bound project it can resolve, and `devteam doctor` repairs a missing or stale pointer in place
  rather than only reporting it. The ADR's claim that the relocation "moves nothing inside a project"
  was exactly why it was incomplete; it now says it moves no *content* there.
- **A portable export shipped plaintext credentials.** `devteam upgrade` retires the whole legacy
  `user-data/` directory to `data/quarantine/`, secrets included, and quarantine was portable and
  included in the default archive — a reviewer extracted a database password from one. Quarantine is
  now `paths.LOCAL_ONLY_STORE_ENTRIES`: portable by content, never in a default export. The export
  filter also classifies by **basename at every path depth**, so a nested or differently-cased
  secret (`env/Credentials.local.json`) cannot escape either.
- **`devteam export --all` packed the live lock directory.** The exclusion tested only the first path
  component, and locks moved to `machines/<id>/locks/` — whose first component is `machines`. A
  restored lock names a pid that does not exist on the receiving machine, and `_break_if_stale`'s
  300-second floor meant the next command polled and then failed with a confusing `ConflictError`.
  Components are now matched at every depth, and the filter and the file count are **one** predicate
  so they cannot drift.
- **The export landed in the repository, world-readable.** The default destination was `Path.cwd()`
  with mode `0644` and no gitignore entry — one `git add -A` from committing an archive of the data
  store. It now defaults to `cache_dir()/exports/`, is `chmod 0600`, and `devteam-data-*.tar.gz` is
  in the managed project gitignore block for the `--to .` case.
- **`machine-id` identified the store, not the machine.** ADR-0007 deliberately places `data/` in the
  Windows **roaming** profile and presents that as a backup feature — and a roaming profile is
  replicated between machines by policy, so the documented Windows layout guaranteed two machines
  answering with one id. Same for a restored disk image, a VM clone, and `$DEVTEAM_HOME` on a network
  mount. The record is now `{"id": …, "created_on": <host>}` and a host mismatch **re-issues** a new
  id and subtree rather than adopting records that describe another machine. A legacy bare-UUID
  record is adopted and annotated, never re-issued — re-issuing would have orphaned the records that
  id already named.
- **Consent travelled with a portable export.** `telemetry` and `auto_update` are `CONSENT_KEYS`
  precisely because consent belongs to one installation, and the existing backfill only adds keys
  that are *missing* — so an imported `preferences.json` already saying `true` silently enabled
  telemetry on a machine whose owner was never asked. `devteam import` now strips both keys, so the
  cascade resolves them as `consent-withheld`.
- **A portable import could take the receiving machine's registry out of the active store.** Promoting
  an archive that carries no machine subtree moved the live `machines/` aside with it, and every bound
  project read as unbound. The local records are carried across first, `machines/` before
  `machine-id` so a failure cannot orphan the identity from the records it names, with rollback and
  staging cleanup on error. A `data/machines` member that is not a directory — a dangling symlink made
  `exists()` false — is now refused instead of misread as a portable archive.
- **`devteam path` and `devteam doctor` wrote to disk.** Both minted `data/machine-id` as a side
  effect of being asked a question, so a second `doctor` diagnosed a world the first one created.
  Both now resolve the identity read-only. `doctor` also reports another machine's record set as
  `warn` rather than `ok` — inert is not the same as expected.
- **`graphify.json` was moved into a per-user store.** It is committed, shared by every developer
  through a deliberate gitignore exception, and `scripts/graphify-refresh.sh` reads it at the
  in-project path. `devteam upgrade` copied it into `data/projects/<id>/` and retired the exception
  that kept it tracked, so graph refresh would have stopped working for everyone else on the next
  pull. `paths.PROJECT_OWNED_RECORDS` is now a third class that stays in the project, and the
  exception survives the gitignore rewrite. If the file cannot be put back after the legacy directory
  is quarantined, the staged copy is kept and named rather than cleaned up.
- **The classifier was case-sensitive and one level deep.** `Credentials.local.json` classified as
  portable while macOS APFS and Windows hand the same file to anything opening the lowercase name,
  and `env/credentials.local.json` escaped the check entirely. `paths.is_machine_local_record()` now
  takes a case-folded basename and `paths.path_is_machine_local()` answers for a whole path.
- **Quarantine was the one part of the store that was not owner-only.** Its directories were `0755`
  holding `0644` files, so containment rested entirely on `data/` being `0700`. Quarantine now goes
  through `jsonio.ensure_dir` (`0700`) and files the upgrade copies are `chmod 0600`.
- **The export manifest disclosed the absolute store path**, and therefore the OS username and home
  layout, to whoever received the archive. Removed.
- **`devteam upgrade` never said to commit the layout change.** `layout` lives in the committed
  `project.json`, so an uncommitted upgrade is invisible to a fresh clone: it comes back on layout 1
  and asks to upgrade again. Observed in an end-to-end run, not reported by the review. The command's
  output now names the file to commit, and also reports both pointers and any project-owned file it
  kept in place.
- **Two defects the round's own fixes introduced, caught by the regression tests written for them.**
  `devteam doctor` still minted a machine identity on a store with no installation: `check_machine()`
  resolved read-only but `check_registry()` reached `registry_file()` through `machine_dir()`, which
  creates one — so `doctor` created the store it had just reported missing. Registry **reads** now
  thread an explicitly read-only id, and no identity means no bound projects. And the guard that
  refuses a non-directory `data/machines` member tested `exists() and not is_dir()`, but
  `Path.exists()` follows the link and is `False` for a **dangling** symlink, which is precisely the
  case the guard was written for; `is_symlink()` is now checked first.
- **The relocation was invisible to a `--json` client.** ADR-0011 makes the desktop app a client of
  this CLI, so a store mutation it could not observe in the document was a contract gap. The result
  now carries `store_relocation`.
- **Every bash hook was blind to layout 2.** They all hardcoded `.dev-team-agents/user-data/`, so an
  upgraded project lost the framework's own enforcement and the upgrade actively fought itself:
  `session-start.sh` recreated the retired directory on every session, which then re-tripped the
  "run `devteam upgrade`" nag permanently for an upgrade that had already run and would refuse to run
  again; `stop/01-session-summary.sh` instructed the agent to recreate the summary in the project,
  re-splitting the episodic layer; and `pre-compact.sh`'s `[ -d user-data ]` guard silently disabled
  the PreCompact summary gate. A shared resolver (`scripts/hooks/lib/data-dirs.sh`) now answers for
  both pointers with the in-project path as the layout-1 fallback, so one code path serves both
  layouts, and the nag fires only when the directory holds something other than a
  `paths.PROJECT_OWNED_RECORDS` entry.
- **The hooks read a preferences file that layout 2 does not have.** They read the v2 source layer
  directly instead of `.dev-team-agents/resolved/preferences.json`, the projection the M2 cascade
  writes and that agents already read — so on layout 2 the session banner reported defaults and the
  telemetry consent check failed closed against a missing file. The hooks now resolve the projection,
  and `session-start.sh`'s key backfill is gated to genuine layout 1 so it never writes into a
  generated file.
- **`skills/shared/project-context/SKILL.md` step 4 pointed at the wrong directory.** The canonical
  context-loading order every agent follows read the session summary through `state-dir`, which now
  names the machine subtree. The justification for not writing a second pointer — "nothing reads it
  yet" — counted only CLI and bash readers and missed the largest reader class: an agent following a
  skill. Both pointers are now written and the skill reads `memory-dir`.
- **Upgrade visibility**: `devteam doctor` reports a stale layout, a missing or wrong state pointer
  and a missing preference projection as `warn` findings; the session banner says the same thing with
  an observable test (a bound project whose `user-data/` still exists) and no JSON parsing.
- 75 new tests (202 total). Beyond the cascade and upgrade coverage, there is now one regression test
  per finding from the review round, each naming the defect it pins: the store import path refusing an
  absolute-target symlink, an escaping hardlink and a device member; a default export carrying no
  secret planted at the top of the legacy memory directory, nested one level down, or spelled with
  different case; `--all` excluding locks at any depth while still carrying the registry and the
  manifests; the machine identity re-issued on a host mismatch but **adopted** for a legacy
  bare-UUID record; consent keys resolving as `consent-withheld` after an import; `graphify.json`
  surviving an upgrade in the project with its gitignore exception intact; quarantine at `0700` with
  copied files at `0600`; and `devteam path` and `doctor` creating nothing on an empty store. The
  export file count and the archive filter are asserted against each other, because they are one
  predicate and a drift between them was previously invisible. `test_paths.py` now exercises every
  machine-local resolver under `darwin`, `win32` and `linux`.
- One behaviour is recorded as **uncovered** rather than tested with a contorted fixture:
  `upgrade.apply`'s keep-the-staged-copy path when a project-owned file cannot be restored needs a
  reliably unwritable directory, which is permission-bit dependent and flaky under CI.

### Fixed — M1 review findings

A five-role review (backend, security, architecture, devops, QA) of the milestone found 43
findings. Every one is resolved below or recorded as a deferred decision; each has a test named
after the failure it prevents.

- **Data loss: three code paths deleted content instead of quarantining it.** `unbind`, a re-`sync`
  and a re-bind in `copy` or `vendored` mode called `rmtree` on real artifact directories — which
  in those modes can hold files the user added. Reproduced with planted files: 0 of 5 survived, and
  the routine `sync --all` after an update was enough to trigger it. Only symlinks are unlinked
  now (they hold no content and `sync` recreates them); everything real goes to
  `data/quarantine/<date>/<project_id>/` via the new `scripts/lib/devteam/quarantine.py`.
- **Data loss: a manifest entry with no `path` deleted the whole project.** `Path(root) / ""` is
  the project root, and the removal helper then took its directory branch — destroying source code
  before crashing on the missing key. `_prune_stale` already guarded this; `unbind` and `doctor`
  did not.
- **Path containment was never checked.** `_is_inside` existed, was correct, and no write path
  called it. A repository that commits `.claude` or `.dev-team-agents` as a symlink relocated the
  whole bind outside the project, and a vendored bind deleted the link's target — reproduced
  against a synthetic `~/Documents/scripts`. `require_inside` is now called before every write and
  every removal, directories are created one component at a time, and the check resolves the
  artifact's **parent** rather than following the artifact into the store.
- **CRITICAL: tarball extraction could write outside the extraction directory.** The member filter
  validated `member.name` and never `member.linkname`, and `extractall` was called with no
  `filter=` — so on any interpreter below 3.14 a symlink or hardlink member redirected every later
  member. Now `filter="data"` where available, plus an explicit floor that rejects absolute and
  escaping link targets, device and FIFO members. Four attack classes are covered by tests.
- **No integrity check on the downloaded release**, while `scripts/lib/installer-fetch.sh` has
  verified the v2 installer against a published digest all along. `devteam update --sha256` pins
  out of band, `DEVTEAM_TARBALL_SHA256` does the same from the environment, and the absence of any
  digest is now reported in the output rather than passed over silently. The store also copies
  trees with `symlinks=False`, so an archive symlink can never land in a version that
  `providers` executes scripts from.
- **`--ref` was interpolated into the download URL unvalidated**, where `../` segments retargeted
  the fetch at another repository — and the semver check ran only after the archive had been
  extracted. Refs are validated against `vX.Y.Z` before the first request, quoted into the URL,
  and every request (including redirects) is restricted to GitHub over https with a response-size
  cap.
- **A bound project had no hook dispatchers at all.** `.claude/settings.json` was never written, so
  the session banner, the `Stop` dispatcher (session-summary enforcement, orphan-skill scan, agent
  lint, ADR-gap check), the `PreCompact` gate and the update check ran nowhere. `hooks.py` now
  merges the four entries into the project's own file, rewrites a stale v2 path in place instead of
  duplicating it, and removes only its own entries on `unbind`.
- **116 shipped path references did not resolve in a bound project** — 103 to
  `.dev-team-agents/scripts/…`, 13 to `.dev-team-agents/templates/…`, including `CLAUDE.md`'s own
  `bash .dev-team-agents/scripts/new-adr.sh`. The bind now creates a `.dev-team-agents/core`
  pointer to the resolved version, recorded in the manifest like any other artifact.
- **`devteam bind --provider opencode` could never succeed**: `install-opencode.sh` hard-requires
  `opencode/plugin/dev-team-agents.ts`, which `CORE_TREES` did not copy — and `providers.detect`
  selects opencode automatically for any project with an `.opencode/` directory. `opencode` and
  `CLAUDE-md` (whose absence left every companion link in the stored `CLAUDE.md` dangling) are now
  copied into each version.
- **`devteam bind --provider codex` vendored 2.3 MB of framework back into the project**, via
  `ensure_claude_framework`, untracked and not ignored — so the next `git add -A` committed it,
  and `migrate` then classified the bind's own output as a v2 install. The mirror pass is skipped
  when the `core` pointer exists, and both the Codex hook path and the opencode plugin resolve
  through the pointer with a v2 fallback.
- **Bash-installer output was invisible to the manifest**, so `unbind` reported "removed 0
  artifact(s)" while leaving 93 entries under `.codex/`. Delegated paths are recorded as
  `kind: "delegated"` in the same list every lifecycle operation walks. Files the installers
  *merge into* — `.claude/settings.json`, `.opencode/opencode.json`, `AGENTS.md` — are reported as
  project-owned instead, and are neither ignored nor removed.
- **A partial bind left artifacts nothing could clean up.** A missing `jq` surfaced from inside the
  opencode installer after 154 symlinks already existed and before the manifest, registry entry or
  exclude block recorded them. Tool checks and the identity-collision check now run before the
  first write.
- **A plain `devteam bind` silently released an existing pin** and moved the project to `current`.
  `pin=None` means "unchanged"; only `devteam pin --release` clears it.
- **`store gc` could delete a pinned version.** The keep-set was computed outside the lock, and
  `gc` took the `core` lock while `pin` took `registry`, so the two could not serialize. Both locks
  are taken, registry-then-core, with the computation inside them.
- **A stolen lock let two writers proceed, and the victim's `release()` freed the thief's lock.**
  `owner.json` now carries a nonce that `release` verifies, a holder whose pid is alive is never
  judged stale, and a caller that lost its lock is told.
- **`.gitignore` with CRLF was rewritten to LF across the whole file**, producing a whole-file diff
  in a committed file on every bind — in exactly the Windows repositories most likely to use `copy`
  mode. The managed block now reads and writes without newline translation and renders itself with
  the file's dominant terminator.
- **`store use` accepted an empty or partial version directory** as `current`, after which every
  bind failed with "core is missing …/agents". Activation applies the same tree validation as
  installation, a `<v>.incoming` staging directory is no longer listed as a version, and a failed
  `--force` install no longer removes the previous tree before its replacement is complete.
- **`migrate --apply` reversed a deliberate `--mode=vendored` bind**, which on disk is
  indistinguishable from a v2 install. It now checks the registry first and refuses with a pointer
  to `devteam bind --mode link`.
- **A linked worktree of a bound repository could not be bound.** It carries the same committed
  `project_id`, which read as a fork collision — and following that advice would have written a new
  identity into a tracked file on a feature branch, renaming the main checkout's identity on merge.
  Same-repository checkouts are now recognised, recorded on the entry, refreshed by `sync`, and
  unbinding one no longer clears the ignore block the others share. (Verified empirically: git
  reads only `$GIT_COMMON_DIR/info/exclude` for a linked worktree, so a per-worktree exclude file —
  the other candidate fix — does not work.)
- **The `--json` contract broke on every argparse-level error**: `devteam teleport --json`,
  `--mode bogus`, `--provider bogus` and a missing `--from` printed usage on stderr and nothing on
  stdout. The parser now routes its own errors through the emitter, an unexpected exception is
  rendered as one document instead of a traceback, and `OSError` in `sync --all` becomes a
  per-project problem rather than aborting the remaining projects with zero bytes on stdout.
- **Exit codes contradicted the documented contract.** `doctor` returned 0 for `warn`-level
  findings and emitted `ok: true` beside `status: warn`; `update` returned 0 while reporting
  projects it had failed to sync. Both now exit 1, `ok` is derived from the outcome, and `update`
  lists the failures in its human output.
- **`doctor` discarded every finding it had collected** when the store was broken — the case it
  exists for. It now reports that as a finding, detects drift in `copy` mode (where it previously
  detected none, on the platform that mode exists for), compares link targets by path components
  instead of substring, distinguishes a broken symlink from a stale one, and checks that the hook
  dispatchers are registered.
- **Store files and directories were world-readable** (0755 directories, and JSON at 0600 only by
  accident of `NamedTemporaryFile`). Modes are explicit now: 0700 for store directories, 0600 for
  store files, and 0644 for the committed `project.json` and `settings.json`, which were being
  written 0600.
- **`project_id` validation accepted a trailing newline** (`$` matches before one), which would
  have produced a directory name with an embedded newline under `data/projects/`.
- **Installer subprocesses inherited the whole environment**; they now get a minimal one with an
  explicitly resolved `bash`, an actionable message naming Git for Windows when it is missing, and
  a truncated stderr in the `--json` hint.
- **CI had no python gate for the floor it supports.** The `python` job is a matrix over 3.9 (the
  declared floor, now enforced in `scripts/cli/devteam`) and `3.x`; testing only the newest
  interpreter is what hid the tarfile defect, since `filter="data"` is the default from 3.14.
  `__pycache__` is ignored at every level and stripped from the package, and the test log is no
  longer truncated to 20 lines.

### Deferred, recorded rather than fixed
- ~~`registry.json` and the per-project manifests hold absolute paths, so the `data/` tree is not
  portable across machines even though the memory in it is.~~ **Resolved in M2.1** — the tree is
  split per machine and a portable export plus each project's committed `project.json` rebuilds a
  bind elsewhere. ADR-0013 amends ADR-0007.
- `state.json:installed_version` is still read by `/devteam:version`, the session banner and
  telemetry, and no v3 path writes it. Recorded in ADR-0007 as the open state-ownership question.
- ADR-0008's memory-survival claims are marked **pending**: identity ships in M1, relocation does
  not.
- Extending shellcheck to `.github/scripts` waits on the `SC2034` work on branch
  `ci/readme-sync-empty-baseline`, to keep the two changes from colliding in `01-lint.sh`.

### Changed
- **Every skill is now linked, at either supported depth.** The v2 installer's two-level loop (`install.sh:599`) iterated `skills/<category>/<name>/` only, so `skills/skill-creator/SKILL.md` — one level up — was never linked into `.claude/skills/`. The bind engine covers both layouts.
- **`CLAUDE.md` split further.** The command table and the per-key frontmatter rules moved to `CLAUDE-md/commands.md`, and the v3 store/CLI reference is in `CLAUDE-md/cli.md`. Content is unchanged — a move, not a rewrite. This is the extraction four consecutive audit passes reported as open (`token-claude-md-…-monolithic`).

### Fixed
- **`helpers/size-limits.sh` failed the build on its own warning.** The `CLAUDE.md` advisory threshold (600 lines, hard limit 700) pushed its finding into the same `VIOLATIONS` array as real violations, so the script exited 1 — and `01-lint.sh` wraps it as `blocking`, whose stated policy is "zero known violations in the tree today". CI was red on `main` for a file the script only warns about. Warnings are now tracked and printed separately, and do not fail the gate.
- **`scripts/new-adr.sh` restarted ADR numbering.** It scanned `adr-[0-9]*.md` while this repository's only ADR is `0006-mobile-pipeline-architecture.md`, so the next ADR would have been `adr-001-…` beside `0006` — two files claiming different numbers under two conventions. Both naming schemes are scanned now, and new files are emitted as `NNNN-slug.md` with four digits.

---

## [2.48.0] - 2026-09-23

### Added
- **Progress Reporting rule in `plan-mode`**: `skills/shared/plan-mode/SKILL.md` now mandates a per-step status update after each approved-plan step completes — a checklist of done/pending steps with elapsed time per step, plus a closing summary with total time when the plan finishes. Applies whether the plan's steps came from the agent or from a checklist the user handed over directly (still subject to the existing mandatory-plan trigger for multi-step tasks). Cross-referenced with `skills/shared/work-feedback/SKILL.md` so the two check-in mechanisms — periodic polling within a background step vs. one report between steps — don't appear to compete.

## [2.47.2] - 2026-08-21

### Added
- **Readability rule for main-window output**: `skills/shared/output-format/SKILL.md` now requires short paragraphs, lead-with-the-point answers, and bullets/tables over prose for anything an agent writes directly to the chat window (plans, explanations, reviews) — loaded by reviewers, `software-architect`, `qa-specialist`, `security-specialist`, `plan-mode`, and `/devteam:explain`. Reduces output tokens as a side effect.

## [2.47.1] - 2026-08-20

### Fixed
- **Comments policy had no length cap**: `skills/shared/comments-policy/SKILL.md` allowed WHY comments but didn't bound how long they could be, letting agents produce large documentation-style blocks in code and config files (observed in nginx config). Added a hard limit — max 3 lines per comment, max 3 comments per contiguous block — extended explicitly to config/infra files, not just source code.

## [2.47.0] - 2026-08-18

### Added
- **`/devteam:merge` command**: wraps `git merge` with target-branch detection (stops if already on the default branch), an isolated worktree/infra-aware quiz — commit + rebase + merge + teardown (recommended, delegated to `skills/shared/worktree/SKILL.md`'s existing finalize routine) vs. commit + merge only vs. merge only — and a nudge toward `/devteam:learn` when its `.learn-last-run` marker is stale relative to the current commit. `opt_out` plan gate, no agent spawn (thin wrapper), same pattern as `/devteam:push`.

## [2.46.1] - 2026-08-18

### Fixed
- **Autonomous Sprint Protocol resolved the worktree/branch decision silently, with no visible confirmation**: the manual Execution Strategy Gate has a step 5 ("Announce the chosen strategy, then proceed to execution"), but the autonomous-mode auto-resolve path (`skills/architecture/orchestration/SKILL.md`) had no equivalent — it read `worktree_active`, acted on it, and moved straight to spawning subagents, so the user had no way to confirm whether an isolated worktree was actually created before file writes started. The protocol now requires a one-line announcement of the resolved worktree/branch decision immediately after auto-resolving and before any subagent is spawned.

## [2.46.0] - 2026-08-18

### Added
- **Periodic work-feedback status table**: while background sub-agents work, the main agent now polls every N minutes (default 5) and prints a table-only status check-in — steps in planned order, ✅/⏳/🕐 status. New `skills/shared/work-feedback/SKILL.md` is the canonical home for the config gate, `ScheduleWakeup` loop mechanics, and table format; wired into `skills/architecture/orchestration/SKILL.md` § Spawn Integrity as check 5. Gated entirely by two new `credentials.local.json` keys, `work_feedback_active` (default `true`) and `work_feedback_interval_minutes` (default `5`) — `install.sh` writes them on fresh installs and additively backfills existing files, and `/devteam:health-check` Category 10 detects and fixes missing keys.
- **Unit-test isolation is now a hard rule**: `skills/testing/test-pyramid/SKILL.md` gained an explicit "no external agents" rule for unit tests (no DB, external API, filesystem, queue, or cache — even test/staging instances), mirrored into `backend-test-specialist`/`frontend-test-specialist`'s Test Quality Standards and enforced with a `[BLOCKING]` check in `backend-reviewer`/`frontend-reviewer`.

## [2.45.1] - 2026-08-17

### Fixed
- **`/devteam:commit` could silently skip documenting a commit**: Step 0 ("Auto knowledge capture") ran `/devteam:learn`'s evidence gathering *before* the commit was made, so its `git log`/`git diff` evidence never saw the commit about to happen, and the session-guard marker (`.dev-team-agents/.learn-last-run`) recorded the **pre-commit** HEAD. A later `/devteam:commit` call in the same session would then see "HEAD unchanged" and skip learn entirely, leaving that commit's work undocumented. The step now runs as Step 6, after commits (and any worktree rebase/merge) complete, so the marker reflects the post-commit HEAD.

## [2.45.0] - 2026-08-17

### Added
- **Commit Rule now ships to installed projects**: the Work Summary Table + skill-load + no-attribution rules previously only reached `/devteam:commit` (wired directly into `commands/commit.md`, which is shipped) — a direct-prompt commit in an installed project had no shipped file telling it to load `conventional-commits` or show the table, because the rule lived only in this source repo's own root `CLAUDE.md`, which `install.sh` never copies. `install.sh` Step 8b now injects the same rule into the target project's `CLAUDE.md`, mirroring the existing pre-compact-auto-summary injection exactly (marker-guarded append). Since `update.sh` re-runs `install.sh`, this backfills existing installs on update. `setup-health-check` Category 6 gained the matching detection + auto-fix for projects that update via health-check instead of re-running `install.sh`.

### Fixed
- **Unscoped full-suite test runs now blocked, not just nudged**: `scripts/hooks/pre-tool-use/02c-full-suite-guard.sh` previously only injected an `additionalContext` reminder, which was easy to ignore in practice. It now hard-blocks (`exit 2`) the narrow case where a command looks like a full test suite run **and** nothing has been touched yet this session (clean working tree, no commits today) — there is no scope to derive from and no in-flight work the run could belong to. A `DEVTEAM_FULL_SUITE_CONFIRMED=1` command prefix lets an explicitly user-requested full run through. All other cases keep the existing nudge.
- **Graphify hint no longer spams every Glob/Grep**: `02-graphify-hint.sh` re-injected the same `additionalContext` block on every single Glob/Grep call for the whole session, compounding in the retained transcript — a confirmed contributor to "Prompt is too long" failures on long sessions. It now fires once per session via a `user-data/.graphify-hint-shown` marker, cleared by `session-start.sh` at the start of the next session.
- **Reviewer and PR flows no longer pull unscoped full diffs into context**: `skills/shared/reviewer-base/SKILL.md` and `commands/pr.md` pulled a full `git diff` into context regardless of size — another contributor to prompt-size overflow on sessions with large diffs. Both now check `git diff --stat` first and fall back to targeted per-file diffs above a size threshold.
- **Work Summary Table row/fallback fixes**: added a branch-name row and a `00`-seconds fallback when the seconds component of the work-start timestamp is unknown.

## [2.44.7] - 2026-08-16

### Added
- **Work Summary Table before commits**: `/devteam:commit` and any direct-prompt commit now show a standardized table (work start, commit request time, duration, worktree, isolated infra) before presenting the commit plan. Canonical definition lives in `skills/shared/conventional-commits/SKILL.md`, wired into `commands/commit.md` Step 5 and referenced from `CLAUDE.md`'s Commit Rule.

## [2.44.5] - 2026-08-15

### Fixed
- **`new-adr.sh` failed on a project's first ADR**: the `LAST=$(...)` pipeline that scans `docs/development/adrs/` for the highest existing ADR number ran `grep -oE 'adr-[0-9]+'` over an empty candidate list when no `adr-*.md` files exist yet. `grep` exits 1 on no match, and under `set -euo pipefail` that aborted the script before the template was ever written — so a fresh project could never create its first ADR. The pipeline is now wrapped with `|| true` so the empty case is tolerated and `LAST` falls back to `0` via the existing `${LAST:-0}` default.

## [2.44.4] - 2026-08-15

### Fixed
- **`update.sh` aborted the whole update on slim installs with opencode/Codex configured**: after a successful core update, it unconditionally re-ran `install-opencode.sh`/`install-codex.sh`, which abort with `exit 3` when the cross-CLI plumbing isn't bundled (slim installs strip it — see `scripts/lib/strip-tarball.sh`). Under `set -euo pipefail` that exit took down the entire update script, even though the Claude Code update itself had already succeeded. `update.sh` now checks for the plumbing first and, when it's missing, skips the provider re-render and prints the `install-provider.sh` bootstrap command instead of failing.
- **`installed_version` was never actually persisted through a normal install or update**: `install.sh` sources `scripts/lib/state.sh` for its `state_get`/`state_set` helpers only when that file happens to sit next to it on disk — true only when re-running the already-installed `.dev-team-agents/scripts/install.sh` copy directly. The far more common paths (a fresh `curl | bash` install, and every run through `update.sh`, which downloads `install.sh` alone to a `mktemp` file) don't have `lib/state.sh` alongside, so they fell back to no-op stubs: `state_set() { :; }`. Step 9's `state_set installed_version "$RESOLVED" ...` silently did nothing, so `state.json` kept reporting the old version forever — `/devteam:update` and the update-check hook would report an update available even right after a successful update completed. The fallback now embeds working `state_get`/`state_set` implementations (same JSON logic as `lib/state.sh`) instead of stubs.

## [2.43.0] - 2026-08-11

### Added
- **`agent_completed` telemetry event**: queues per-agent token usage and the actually resolved model (not the `tiers.json` config) at Stop time. `scripts/hooks/lib/agent-usage.sh` incrementally scans the session transcript for `Agent` tool_use/toolUseResult pairs (same byte-offset-cache technique as the disabled notifier hook) and sums usage from each agent's own output file. Dedup is by transcript offset rather than confirmed agent completion, since the parent transcript's `toolUseResult` was never observed transitioning out of `async_launched` — a still-writing agent is undercounted and not retried later, a documented tradeoff rather than unverified completion detection. `effort` is intentionally not collected: no empirical evidence it is exposed anywhere in the transcript.
- **`ingestion-api` skill**: new architecture skill wired into `backend-developer`, `database-specialist`, `devops-specialist`, and `software-architect`.
- **`sse-streaming` skill**: new skill with Server-Sent Events guidance, wired into `backend-developer`, `backend-reviewer`, `frontend-developer`, and `software-architect`.
- **HTTP client connection pooling guidance** added to the `resilience` skill, referenced from `backend-developer`.
- **Generic WebSocket best practices** documented in the `realtime` skill's implementation reference.
- **Provider embeddings/RAG comparison reference** added to the `llm-integration` skill.

### Changed
- **Re-enabled the `PreToolUse` telemetry queue and `Stop` telemetry flush hooks** (`02b-telemetry.sh`, `05-telemetry.sh`), disabled since 2026-08-06 pending review. `agent_spawned`, `command_invoked`, and `session_end` are collected again for any installation with `telemetry: true` — installations that already had it enabled do not need to re-consent, since `telemetry`/`auto_update` are never backfilled to `false` once explicitly set to `true`. `PRIVACY.md` and `CLAUDE-md/hooks.md` updated to match; both files now document the two hooks' coupling — re-enable together, never one alone, or events queue with nothing to flush them (or vice versa).

### Fixed
- **Telemetry queue was cleared even when delivery to PostHog failed**: `telemetry-send.sh`'s flush swallowed `curl`/`wget`'s exit status and unconditionally cleared the queue and bumped `last_flush` afterward, so a network failure during flush silently discarded events that were never actually sent. The real exit status is now captured, and the queue is only cleared on confirmed delivery.
- **Telemetry doc/behavior drift and a few robustness gaps**: `PRIVACY.md` documented three events (`agent_spawned`, `command_invoked`, `session_end`) that weren't being collected at the time because their hooks were disabled; `scripts/lib/telemetry-guard.sh` interpolated the preferences path directly into a Python source string instead of passing it as an argument; the anonymous install ID lived only in `telemetry-queue.json` and was regenerated if that file was ever lost. Guard now reads the path via `sys.argv`; the ID is persisted in `state.json` with the queue file kept as a fallback for existing installs.

## [2.42.0] - 2026-08-11

### Added
- **`/devteam:status` command**: runs `git status`/`git diff`/`git log` in a single bash call and prints branch, worktree, unstaged/staged changes, last 5 commits, and totals as formatted markdown tables. Accepts an optional `<branch-name>` argument to inspect a branch other than the current one — full unstaged/staged tables when that branch has a linked worktree checked out, commit history only otherwise. No agent spawn, minimum token cost.

## [2.41.2] - 2026-08-11

### Changed
- **`/devteam:install` prioritizes native Windows installs over WSL**: `skills/devops/tool-installers/SKILL.md` previously routed every Windows install through WSL unconditionally. It now checks for `winget`/`choco`/`scoop` first and uses native per-tool commands (e.g. `winget install BurntSushi.ripgrep.MSVC`) when available, falling back to WSL only when no native manager is present or the native install fails. Added a short manual fallback (get `winget`/Scoop, or activate WSL) for when neither path works.

## [2.41.1] - 2026-08-11

### Fixed
- **`graphify-refresh.sh` failed on every installed project**: it sourced `state.sh` via `$PROJECT_ROOT/scripts/lib/state.sh`, a path that only resolves when the script runs inside this repo itself. Once installed under `.dev-team-agents/`, that path doesn't exist and the script errored on every run (`No such file or directory`), silently disabling graphify change-detection. Now resolves `state.sh` relative to the script's own location (`BASH_SOURCE`), matching the pattern `scripts/new-adr.sh` already used.
- **Symlink repairs could silently recur on Windows**: `fix-symlinks.sh` could report "repaired" or "nothing to fix" while the underlying problem returned on the next `git checkout`/`pull`/`stash`/`reset --hard`, or on a teammate's fresh clone. Cause: when a `.claude/agents/dev-team`, `.claude/commands/devteam`, or `.claude/skills/<name>` symlink was first committed on a machine without native symlink support, its git blob stays mode `100644` (plain file) forever — `ln -s` fixes the working tree but never touches that committed blob. `fix-symlinks.sh` now detects this via `git ls-files -s` and prints `[DEVTEAM:SYMLINK_COMMIT_NEEDED]` with the exact `git add`/`git commit` needed to make the fix permanent; `/devteam:symlinks` and the health-check docs surface it distinctly from a plain repair.

## [2.41.0] - 2026-08-11

### Added
- **`/devteam:version` command**: prints the installed dev-team-agents version in the exact `[DEVTEAM:SESSION_BANNER]` layout `session-start.sh` shows at session start, on demand. Zero agent spawn, single bash call reading `installed_version` from `state.json` (same `CHANGELOG.md` fallback chain as the session banner) — built for minimum token cost, not routed through a subagent.

### Changed
- **Health-check No-Destruction Rule gained one narrow, canonical exception**: a `<name>.pre-migration.bak` file written by `state_migrate_legacy` may now be deleted, but only after Category 3 independently re-confirms its mapped key already holds a value in `state.json` (`BAK_CONFIRMED` vs `BAK_UNCONFIRMED`). Previously these accumulated forever in every project's `user-data/` root — the rule said "never deletes" with no path to clean up files that, by construction, had already had their sole piece of information durably copied elsewhere.

## [2.37.1] - 2026-08-09

### Fixed
- **Session identity banner was never visible to the user**: `scripts/hooks/session-start.sh`'s banner (added in 2.36.0) assumed `SessionStart` hook stdout prints to the terminal like a plain shell script. It doesn't — Claude Code delivers it as context for Claude, not as rendered terminal output, so the banner was silently invisible on every provider. The hook now tags the block with `[DEVTEAM:SESSION_BANNER]`, and a new rule in `CLAUDE-md/hooks.md` § Session Start Banner — Echo Rule instructs Claude to reproduce it verbatim as the first thing in its first reply of the session.
- **`Stop` hook payload temp file collided on macOS**: `scripts/hooks/stop.sh` used `mktemp /tmp/devteam-stop-payload.XXXXXX.json` — BSD/macOS `mktemp` only substitutes `XXXXXX` when it is the literal end of the template, so the trailing `.json` suffix made it create a file with the literal, unrandomized name instead. The first `Stop` on a machine silently created that literal file; every `Stop` after it failed with `mkstemp failed ...: File exists`. Dropped the `.json` suffix — no consumer of `DEVTEAM_HOOK_PAYLOAD` depends on the extension, they all read it as a plain file path.
- **`/devteam:install` listing table was hand-aligned columns, not a markdown table**: `commands/install.md` Step 2 now renders the tool status list as a proper `| Tool | Gain | Status |` table.

## [2.37.0] - 2026-08-09

### Changed
- **`worktree_path` default moved to the project root**: the default value of `worktree_path` changed from `.dev-team-agents/worktrees` to `.worktrees`, and the matching `.gitignore` entry follows. Applies only to a fresh `preferences.json` — an existing file is never rewritten. Updated across the canonical default (`scripts/lib/preferences-defaults.json`), the installer, every skill that reads or documents the key, and all docs/README mirrors.

## [2.36.0] - 2026-08-09

### Added
- **Session banner**: `scripts/hooks/session-start.sh` now prints a one-time identity banner at the start of every session — name, installed version (with a `CHANGELOG.md`-based fallback for this repo's own self-hosted install), repo link, conversation language, auto-update status, and worktree status. Replaces the old standalone "Conversation language" line.

## [2.35.1] - 2026-08-09

### Changed
- **`worktree` skill — unified naming rule made explicit**: worktree directory, branch, and (when Docker isolation applies) Docker Compose project/container names always derived from the same `<context>/<brief-title>` slug, but this was only implicit across `SKILL.md` and `docker-isolation.md`. Added an explicit "Unified naming" bullet to `SKILL.md` → Key Rules and a cross-reference in `docker-isolation.md`, so agents state the rule instead of inferring it.

## [2.35.0] - 2026-08-09

### Added
- **Full-suite test guard**: `skills/shared/scoped-test-execution/SKILL.md` (never run the full test suite without explicit user request) was only enforced inside `/devteam:*` agent routing, via `project-context`'s mandatory load — a plain main-loop session never triggered that load and could self-escalate to an unscoped full-suite run. `scripts/hooks/session-start.sh` now injects the rule unconditionally into every session, and a new `scripts/hooks/pre-tool-use/02c-full-suite-guard.sh` nudges (does not block, per this repo's PreToolUse convention) when a `Bash` command looks like an unscoped full-suite run (pytest/jest/phpunit/go test/gradle/flutter/cargo/rspec with no path/filter).

## [2.34.2] - 2026-08-08

### Fixed
- **`worktree` skill — teardown could destroy uncommitted work**: `git worktree remove` deletes uncommitted/untracked content silently, and the finalization flow (`references/branch-flow.md` Step 8) ran it right after merge with no check on working-tree state. A worktree with no commits — abandoned, or merged in a sibling worktree — lost all its edits on teardown with no warning. Finalization now runs `git status --porcelain` before removal; a dirty tree aborts teardown and asks the user (commit / discard / keep the worktree) instead of proceeding.

## [2.34.1] - 2026-08-08

### Fixed
- **`scripts/install.sh` — orphaned `.dev-team-agents.old.*` / `.new.*` swap directories**: the install/update swap (Step 2c) renamed the previous installation aside before removing it, but the final `rm -rf` was best-effort (`|| true`) and never retried, so a process killed mid-swap — or a failed removal on a locked/permission-denied file — left the backup on disk forever, with no warning. Install now self-heals any stray `.old.*`/`.new.*` directory from a previous interrupted run at startup, and `_cleanup()` retries the removal on exit and prints an explicit warning with the path if it still fails, instead of swallowing the error silently. `/devteam:health-check` Category 3 also now detects and removes any leftover swap directories as a safety net.

## [2.34.0] - 2026-08-08

### Added
- **`/devteam:sync-rules` — mode selection**: a new Step 2 asks via `AskUserQuestion` whether to apply every surviving candidate automatically ("Apply all automatically", recommended) or review each one individually, before scanning starts. `--all`/`--yes` still skips straight to all-mode without the quiz. Previously the command always confirmed one candidate at a time with no way to batch-apply.

## [2.33.0] - 2026-08-08

### Added
- **`/devteam:sync-rules` command** (`commands/sync-rules.md`) — scans `docs/` for conventions documented only in prose, dedupes against `docs/development/reuse-guidelines.md`, and runs `/devteam:rule`'s classify → propose → confirm → append routine per candidate. Fixes the gap where a documented convention (e.g. a response-envelope rule) never becomes a mechanically enforced registry row, so neither `reuse-lint.sh` nor the review gate can catch a violation.
- Wired into `install.sh` and `update.sh` (post-run suggestion to run the scan) and into `/devteam:health-check` Category 11, which now stays detection-only and points to the command instead of duplicating its classify/propose logic.

## [2.32.1] - 2026-08-08

### Fixed
- **`orchestration` skill — Spawn Integrity check 4 (Liveness)**: the orchestrator had no way to distinguish a subagent that was still executing from one that had silently stalled or died — its only signal was the final returned message, so a status question mid-run got answered from stale assumption. Now it notes spawn time, tries any available status/output check before answering, and states explicitly that completion can't be confirmed instead of asserting "still running".

### Added
- **`/devteam:commit` — Step 2.5 unrelated-changes quiz**: before staging, cross-references unstaged/untracked files against what was actually touched in today's session and asks via `AskUserQuestion` how to handle anything that doesn't match, instead of silently sweeping unrelated work into the commit plan.

## [2.31.0] - 2026-08-06

### Added
- **`data-fetching-integrity` skill** (`skills/architecture/data-fetching-integrity/SKILL.md`) — tool-agnostic gate for duplicate/redundant API calls in SPA/SSG frontends: symptom table (double-fire on mount, re-fetch on every render, siblings independently fetching the same resource, avoidable waterfalls, no de-dupe for concurrent identical requests, un-debounced fetch-on-input), root causes, and prevention rules.
- **New mandatory rule wired into `frontend-developer`, `frontend-reviewer`, and `qa-specialist`** — developer loads the skill before writing fetch logic, reviewer flags a match as `[BLOCKING]`, QA validates via the network panel as `[BLOCKER]`. Added as a pre-delivery item in `skills/shared/frontend-done-checklist/SKILL.md`.

## [2.30.2] - 2026-08-06

### Fixed
- **`/devteam:commit` no longer bundles `graphify-out/` regenerated output into the task's commit** — new "Graphify isolation" rule in `commands/commit.md` always splits any staged or unstaged `graphify-out/` changes into their own trailing `chore(graphify): ...` commit, after the task's other layered commits.

## [2.30.1] - 2026-08-06

### Fixed
- **PreCompact block now prompts instead of silently complying** — `CLAUDE-md/hooks.md` documents that `pre-compact.sh` can only emit plain text, so on its "SESSION SUMMARY REQUIRED" block Claude must use `AskUserQuestion` (generate automatically / write it myself / show a draft first) instead of writing the entry without asking.

## [2.30.0] - 2026-08-06

### Added
- **`/devteam:push` command** — thin wrapper around `skills/shared/github-actions/SKILL.md`; asks a CI/CD-aware quiz (watch CI + auto-fix vs. push-only vs. other) when GitHub Actions is configured, otherwise pushes normally. `plan_gate: opt_out`.
- **CI/CD-aware quiz before pushing** — `skills/shared/github-actions/SKILL.md` now asks the user (via `AskUserQuestion`) whether to watch CI or just push, instead of always watching. The same quiz gates the push triggered by `/devteam:pr`'s `gh pr create`.
- **`ci_cd_detected` preference** — caches the GitHub Actions detection result in `preferences.json` (`null` = unchecked, `true` trusted as-is, `false` always rechecked).
- **Push as a session-summary finalization signal** — `/devteam:push` and the push inside `/devteam:pr` now write today's `session-summary.md` entry right after a successful push if one is missing, instead of waiting for session end.

## [2.29.0] - 2026-08-03

### Added
- **Health check staleness notification** — `session-start.sh` now warns when `/devteam:health-check` hasn't run in over `docs_stale_after_days`, or has never been recorded on a project already in motion. `/devteam:health-check` (Step 4) and `setup-health-check/SKILL.md` (Flow step 5) now write today's date to `.dev-team-agents/user-data/.last-health-check` on every run.
- **Uncommitted-progress warning** — `stop/04-notifier.sh` fires a one-time-per-session `warning` when the turn count passes the new `session_no_commit_turns` preference (default `8`) with a dirty working tree and no commit since the session started (tracked via `.dev-team-agents/user-data/.session-head`, written by `session-start.sh`). Catches the case where a crash, `/clear`, or context compaction would lose the most.

## [2.28.1] - 2026-08-03

### Fixed
- **Context-window warnings (`context_window_percent_warning`/`_limit`) now fire in purely conversational sessions** — `stop/04-notifier.sh`'s `DEVTEAM_NO_CHANGES` fast-path used to skip the entire context estimation block whenever no file changed, so sessions with no edits never got warned no matter how full the context actually was. The fast-path now only skips the once-per-day tip lookup.
- **Context-window estimation is now exact instead of a compensated heuristic** — the transcript-based method used to sum `input_tokens + output_tokens` across every turn and apply `transcript_multiplier` (1.8) to correct for the resulting drift; because of prompt caching each turn's `input_tokens` already includes the full prior conversation, so the sum silently double-counted history and grew unboundedly. It now reads only the LAST usage entry's `cache_read_input_tokens + cache_creation_input_tokens + input_tokens` — the exact context size sent on the most recent API call. `transcript_multiplier` is deprecated (no-op, kept for backward-compat reads) and documented as such across `notifications.md`, `preferences.md`, `user-preferences/SKILL.md`, and both installation guides.
- **opencode sessions now get the same accurate context estimation as Claude Code** — `opencode/plugin/dev-team-agents.ts` used to invoke `stop.sh` with no stdin at all on `session.idle`, so the transcript-based method could never activate there and every opencode session silently used the coarse turn-count fallback. The plugin now fetches the last assistant message's token usage via `client.session.messages()` and passes a synthetic transcript payload shaped like Claude's, requiring no change to the shared bash parsing. Codex needed no change — its usage schema already parses correctly under the same keys.
- **`auto_update` no longer fails silently when `.installed-version` is missing or corrupted** — `pre-tool-use/01-check-updates.sh` used to `exit 0` with zero diagnostic; it now prints a message pointing at `/devteam:health-check`.
- **Auto-update no longer reports success when it actually failed** — the "updated to $latest" notification used to fire unconditionally even when `uc_perform_auto_update` failed (e.g. a partial install missing `installer-fetch.sh`); it now checks the return code and falls back to the "update available" notice on failure.

## [2.28.0] - 2026-08-03

### Added
- **Token economy in subagent delegation** — `skills/architecture/orchestration/SKILL.md` gains two mandatory rules: Subagent Report Economy (every spawn prompt must instruct the subagent to close with a concise report — no dumped file contents, command logs, or step-by-step narration — since a subagent's final message is the only thing that reaches the orchestrator's context) and Spawn Prompt Economy (pass condensed, already-synthesized project context instead of a re-read instruction, and reference an on-disk plan by file path + section instead of pasting the full plan into every parallel spawn)

### Changed
- **`project-context/SKILL.md` split for lighter per-agent loads** — First-Time Setup Guard, Session Summary Write Rules, and the Immutability Warning moved to `skills/shared/project-context/references/`, loaded only on their trigger condition instead of unconditionally on every load; the always-loaded body drops from 372 to 297 lines with no loss of coverage

## [2.27.3] - 2026-08-03

### Added
- **Python 3 is now documented as a prerequisite** and checked as a non-blocking warning — `install.sh` warns with OS-specific install instructions (macOS/Linux/Windows) when `python3` is missing instead of failing silently later; `/devteam:health-check` gained Category 12 (Python Prerequisite) with the same warn-only behavior; `README.md`/`README.pt-BR.md` document it in a new Prerequisites section

## [2.27.2] - 2026-08-03

### Fixed
- **`install.sh`'s directory swap now falls back to copy+delete when a rename fails even after retries** — v2.27.1's retry-only fix assumed transient locks, but on WSL a project under `/mnt/<drive>/...` (DrvFs) can fail a whole-directory `rename()` reliably, with nothing locked. `_mv_or_copy` tries the retried rename first and falls back to an explicit `cp -R` + `rm -rf` before giving up; the error message now also names DrvFs as a possible cause on `/mnt/` paths

## [2.27.1] - 2026-08-03

### Fixed
- **`install.sh` retries the directory renames used to swap `.dev-team-agents` into place** — on Windows a single locked file (open editor, terminal `cd`'d into the folder, antivirus real-time scan) could fail the whole-directory `mv` and abort the update; the swap now retries up to 5 times with a 1s backoff before failing, and the resulting error message names the exact directory and likely causes instead of a raw `mv` permission error
- **`graphify-refresh.sh`'s change-detection gate is no longer defeated by `SIGPIPE` under `pipefail`** — `grep -q` closing the pipe on `git log`/`git diff` made the gate silently skip rebuilds, and the output swap could abort silently on macOS's deny-delete ACL on `graphify-out/cache`, losing the freshly built graph; both failure modes exited 0, so the graph went stale with no visible signal. Health check Category 5 now validates `graphify.json` content and every `targetPaths`/`manifestPaths` entry, checks output integrity, and actually runs the refresh script to confirm it rebuilds instead of trusting that `graphify-out/` exists

## [2.27.0] - 2026-08-02

### Added — Consistency-loop fixes across coding and design agents
- **`reuse-guidelines` is now consulted before creating, not just at review time** — `frontend-developer`, `ui-ux-designer`, `backend-developer`, `database-specialist`, `devops-specialist`, `mobile-developer`, and `software-architect` all check `docs/development/reuse-guidelines.md` for a canonical implementation before proposing anything new
- **`ui-ux-designer` auto-switches to Consultive Mode** after `frontend-developer` reports UI changes in the same session, instead of waiting to be asked
- **`software-architect` gained a live Consultive Mode alongside `backend-developer`**, flagging `[ARCH-DEVIATION]` in-session instead of only at the post-hoc Quality Gate; `backend-developer`'s done-checklist now requires resolving it first
- **`design-system-audit`'s Design Mode template now fits the 80-line cap** enforced by `docs-sync` for `docs/design/design-system.md`, instead of a template that could never fit it
- **New non-blocking `design-token-lint` Stop hook** reports hardcoded CSS `px` values outside `var(--...)` tokens as a nudge, without blocking the session
- **ADR creation now checks for an existing ADR on the same topic first** — `skills/shared/adr/SKILL.md` gained a Check Before Creating step, `/devteam:adr` loads it before scaffolding, and `new-adr.sh` prints existing ADR titles as a mechanical reminder, closing a gap where `/devteam:adr`, `/devteam:learn`, and `software-architect` could each independently create a duplicate ADR for the same decision

## [2.26.0] - 2026-08-02

### Added — Spec layer between overview and sprints, with a living-spec amendment protocol
- **`product-analyst` now writes one testable spec per feature** (`docs/specs/<feature>.md`, `Given/When/Then` acceptance criteria, `touches`/`depends_on`) before generating sprints, using the new `templates/spec-template.md` and `skills/shared/spec-gate/SKILL.md`
- **A mechanical gate auto-spawns `software-architect`** to write `<feature>-contract.md` whenever a spec's `touches` field spans more than one layer or introduces a new API/schema — no user request needed
- **Execution agents and `qa-specialist` now treat the linked spec as the implementation and validation boundary**, asking rather than assuming when something isn't covered, instead of re-interpreting the sprint task text
- **A Living Spec amendment protocol keeps the spec current after implementation**: business-level divergence is amended in place by the executing agent, interface-level divergence goes through `software-architect`, and every amendment is logged in the spec's new `Amendment Log` section
- **A Spec Sync Gate at the end of work** has `qa-specialist` verify the spec still matches what was built and every amendment carries a reason, tagging drift `[SPEC-DRIFT]` and treating it as a `[BLOCKER]`
- **A hard gate blocks marking a feature done while an open assumption remains** — every assumption must resolve to an answered question, a spec amendment, or an explicit blocker before hand-off, enforced by `qa-specialist`'s Definition of Done check
- **A new `skills/shared/feature-learn/SKILL.md` fires automatically at the end of `backend`/`frontend`/`fullstack`/`mobile` sessions**, promoting spec amendments and non-obvious findings into docs, wiki, or an ADR (scoped mirror of `/devteam:learn`) so knowledge compounds feature-to-feature instead of aging unpromoted in `session-summary.md`

## [2.24.7] - 2026-08-02

### Fixed — Codex now routes guided choices through `request_user_input` and audits that generation
- **The Codex renderer now maps `AskUserQuestion` explicitly to `request_user_input` in Plan mode and rewrites quiz payload examples into the Codex shape.** Generated Codex command skills now preserve structured choice payloads in a form the runtime can actually consume instead of only describing an abstract quiz flow
- **Codex no longer silently degrades guided choices into inline prose when the session is outside Plan mode.** The rendered instructions now require a `/plan` retry when `request_user_input` is unavailable, so commands that depend on interactive branching stop pretending to offer a native chooser they cannot render
- **`/devteam:health-check` now verifies the new Codex quiz generation explicitly.** The Codex provider checks inspect rendered skills for `request_user_input`, `/plan` retry guidance, and absence of the old plain-text-degrade wording, then repair drift by re-running `install-codex.sh`

## [2.24.6] - 2026-08-02

### Fixed — Codex preserves structured quizzes and provider rewrites stay isolated
- **The Codex renderer no longer flattens `AskUserQuestion` flows into plain-text prompts or strips quiz JSON blocks.** Rendered Codex skills and agents now preserve the original structured choice flow so dynamic quizzes, confirmation gates, and guided branching survive the provider adaptation
- **Codex tool-convention notes now instruct the runtime to use structured user input whenever the current surface exposes it, with plain-text fallback only as a last resort.** This aligns the generated artifacts with the actual Codex app/runtime behavior instead of hard-coding a degraded interaction model
- **The opencode agent renderer no longer passes through Codex-only body rewrites.** This removes a real cross-provider leakage bug in the render pipeline and keeps provider-specific adaptations scoped to the intended target

## [2.24.5] - 2026-08-02

### Changed — Codex now standardizes on `$devteam-*` only
- **The Codex renderer and installer no longer treat `/prompts:` as a supported command surface.** Rendered Codex commands now exist only as project-local skills under `.codex/skills/devteam-*/SKILL.md`, and the surrounding command-map/docs text was updated to make `$devteam-*` the sole official invocation path
- **Legacy prompt aliases are now handled only as drift cleanup.** `install-codex.sh`, the health-check references, and the compatibility notes still detect and remove old `.codex/prompts/devteam-*.md` leftovers, but the harness no longer offers or documents prompt alias installation as part of normal Codex usage

### Fixed — `devteam:commit` no longer dead-ends on unstaged-only changes
- **When a project has modified files but nothing staged, `/devteam:commit` now routes through a structured decision instead of stopping on a plain-text blocker.** The command asks whether it should stage everything and commit, just show the commit plan, or abort
- **Re-running `install-codex.sh` from the project's own `.dev-team-agents` copy now works.** The materialized runtime now includes the minimal render plumbing required for `--source .dev-team-agents`, skips self-copy loops safely, and bootstraps the notifier state files expected by hooks and health-checks

## [2.24.4] - 2026-08-02

### Fixed — Codex CI fixtures no longer expect the removed project-local prompt directory
- **The slim-bootstrap contract test now validates the installed Codex project shape against command skills, not `.codex/prompts/`.** The skills-first migration intentionally stopped creating project-local `devteam-*.md` prompt files, but the bootstrap assertion still `find`ed that directory and failed even when the install was correct
- **The Codex installed-fixture validator now requires `.codex/skills/devteam-*` and rejects leftover `.codex/prompts/devteam-*.md` files.** This brings CI in line with the new installer behavior and catches regressions back to the legacy layout instead of enshrining it

## [2.24.3] - 2026-08-02

### Fixed — Codex installs now converge old projects to the new skills-first layout
- **`install-codex.sh` now removes legacy project-local prompt aliases under `.codex/prompts/`** when refreshing a project. Older Codex installs kept `/prompts:devteam-*` files inside the repo; re-running the installer now migrates them to the supported shape: project-local `$devteam-*` skills in `.codex/skills/`, with `/prompts:devteam-*` available only as optional user-local aliases in `~/.codex/prompts`
- **`update.sh` now re-runs the Codex installer when a project has `.codex/` config**, just as it already did for opencode. That means `/devteam:update` now repairs stale Codex layouts and refreshes generated agents, hooks, and command skills instead of leaving Codex installs partially outdated
- **The Codex health-check now treats project-local `.codex/prompts/devteam-*.md` files as legacy drift**, so it can point the user to the canonical repair path instead of accepting the old layout as healthy

## [2.24.2] - 2026-08-02

### Fixed — the Codex port now matches the runtime that actually executes the harness
- **Codex command prompts no longer pretend to pin runtime model/effort.** In Codex, those settings apply to `.codex/agents/*.toml`, not to `.codex/prompts/*.md`; the renderer now keeps prompt metadata informational and leaves the enforcement to the spawned agents
- **The Codex renderer no longer emits invalid quiz-tool instructions.** Claude-specific `AskUserQuestion` phrasing and embedded quiz JSON are rewritten into direct plain-text questioning so the rendered Codex artifacts stop referring to nonexistent tool calls
- **The Codex compatibility checker now validates the artifacts the port actually ships.** It scans prompts, agents, and generated skills, and fails on stale pseudo-tool residues and misleading prompt model metadata

### Added — a skills-first Codex entrypoint alongside the legacy prompt surface
- **Every Codex command now renders twice:** as the existing compatibility prompt `/prompts:devteam-<name>` and as an explicit skill `$devteam-<name>`
- **`install-codex.sh` now installs both entrypoints** and documents `$devteam-*` as the forward-compatible path while keeping `/prompts:devteam-*` available
- **The setup-health-check references now validate the full Codex install shape** — hooks, generated prompts, generated `$devteam-*` skills, and `.codex/agents/*.toml` `model` / `model_reasoning_effort` against `tiers.json` including `agent_effort` overrides

## [2.24.1] - 2026-08-02

### Fixed — the opencode installer silently produced an empty command block
- **`install-opencode.sh` handed the whole command snippet to `jq` as an exec argument** (`jq --argjson new "$CLEAN_JSON"`). Every command body is embedded in that JSON as a `template` string, so it grows with the roster — adding `/devteam:explain` pushed it past `ARG_MAX` and the merge died with `jq: Argument list too long`, leaving `.opencode/opencode.json` with `"command": {}`
- **The snippet now reaches `jq` through a temp file, read with `--slurpfile`**, which has no size ceiling
- **`v2.24.0` carries the defect**: an opencode install from that tag registers zero slash commands. Use `v2.24.1` instead. Claude Code and Codex installs are unaffected — neither path goes through this merge
- Caught by the two CI jobs that exist for exactly this, `slim-bootstrap` and the opencode installed-fixture validator; both now report 26 commands

## [2.24.0] - 2026-08-02

### Added — `/devteam:explain`, a glossary you can reach without leaving the session
- **`/devteam:explain SPA` or `/devteam:explain SPA, SSR, tenant, middleware`** — explains a term, acronym, or piece of jargon that came up in the conversation. Acronyms and initialisms are always expanded on the heading line; every term gets what it is, **the problem it solves**, and a concrete example — a code block in the project's own language when the concept is a code concept
- **Short by design.** Two sentences for the definition, one or two for the problem, the shortest example that shows the point, and an explicit list of things never to write — no opening line about the question, no restatement of what was asked, no closing summary, no "the topic goes deeper than this" caveat
- **It draws when the term is a shape.** A fenced `mermaid` block for a flow (middleware, CI pipeline), an exchange between parties (OAuth, webhook), containment (multi-tenancy, subnets), or a lifecycle (saga, order status) — capped at three to seven nodes, with edges labelled by what actually moves. It deliberately does **not** draw for a definition, a property, or a convention (`idempotent`, `DTO`, `camelCase`): a box with the word inside it teaches nothing and makes a short answer feel long, which is the failure the command exists to avoid
- **It answers in the main context and spawns no agent.** That is the point, not an omission: the terms come from the live session, and a subagent receives only the prompt text — it would lose the message where the term appeared, the file it was about, and the decision it belonged to. The command grounds each term in the session first, the repository second (citing `file:line`), and only then explains it generically
- **It always closes by offering an interactive quiz** — application questions rather than recall, one at a time, each wrong option a real misconception, and feedback that names the misconception instead of just pointing at the right letter
- Joins `update`, `symlinks` and `health-check` as a row whose `agent` is filler; it is `conditional` on the plan gate and, like `/devteam:review`, carries no plan-gate step because it writes nothing

### Added — commands can pin their model on Claude Code
- **`commands/<name>.md` may now open with a YAML frontmatter block, and `model:` in it pins that command's body.** Until now `commands.json` `tier` was inert on Claude Code, which symlinks command bodies and never passes them through the render engine — the tier only ever took effect on opencode and Codex
- **The seven `repetitive` commands** (`docs`, `pr`, `commit`, `learn`, `update`, `symlinks`, `health-check`) carry `model: haiku`. The other eighteen carry no key and keep inheriting the session
- **Restricted to `repetitive` on purpose, with the argument that already keeps `effort:` sparse:** the key *overrides* the session's model. Pinning `/devteam:plan` to `opus` would silently undo a user who lowered the session for cost; a `haiku` pin can only ever cost less than what they chose. `/devteam:explain` is `repetitive` and deliberately carries **no** pin — its output is a teaching explanation grounded in the user's own code, and the session model is the one they picked for that
- **`check_command_roster()` in `helpers/agent-lint.sh` now enforces it** — a pin outside `repetitive` fails, and a pin inside it must equal `tiers.json.repetitive.claude`. Presence is permitted, not required. All three branches were negative-tested
- The `commands.json` `_comment` had stated the opposite (*"do NOT add frontmatter to commands/*.md directly — Claude Code parses them as body-only"*). Claude Code does read command frontmatter; the note is replaced by `_claude_model_pin`, which records the rule and the reasoning

### Fixed
- **The renderer now strips command frontmatter before emitting the opencode template and the Codex prompt.** Command bodies were read with a raw `read_text()`, so the new YAML block would have been emitted as literal text at the head of every `template` string and every Codex prompt. `render_command_claude` still re-reads the source file, so Claude receives it byte-identical — verified against the CI contract checker on all three providers

## [2.23.2] - 2026-08-01

### Fixed — two `commands.json` rows ran an agent on a model that was not its own
- **`tester` was `tier: repetitive` while its lead `backend-test-specialist` is `backend-exec`** — which also contradicted the `CLAUDE.md` rule against putting a test agent on that tier. On opencode the command rendered `kimi-k2.5` for an agent whose own file declares `kimi-k2.7-code`
- **`health-check` was `tier: backend-exec` while naming `setup-assistant`, a `reasoning` agent.** The command spawns no agent at all — the field is filler the renderer requires — so it now names `technical-writer` at `repetitive`, matching `update` and `symlinks`, the two other `opt_out` runners
- **The fields are not independent knobs.** On opencode the snippet's `agent` makes the command run *as* that agent while `model` comes from the **command's** tier. 23 of the 25 rows already mirrored their lead agent's tier; the rule was simply never written down or checked

### Added
- **`check_command_roster()` in `helpers/agent-lint.sh`** — every command's `agent` must exist in `agents/`, and its `tier` must equal that agent's tier. The CI contract checker validates the *rendered* output and only catches a dangling ref, so the source-side rule lives in the lint, alongside the orchestration-roster check that exists for the same reason
- **`_tier_rule` and `_filler_agent_note` in `scripts/lib/commands.json`**, and the matching rule in `CLAUDE.md` next to the command table

### Fixed — commands ignored their lead agent's effort override
- **The same defect on the effort axis.** `resolve_effort()` was called with `agent=None` for commands, so a command took its tier's effort and skipped the `agent_effort` override of the agent it runs as. `devteam:tester`, `devteam:dba`, `devops` and `qa` rendered `default`/`medium` for agents that declare `low`
- **The renderer now passes the lead agent from `commands.json`.** All 25 commands render an effort that matches the agent they run as — verified across opencode and Codex
- `tester` had been masking this: its old (wrong) `repetitive` tier produced `low` by accident, so fixing the model exposed the effort mismatch that was underneath

## [2.23.1] - 2026-08-01

### Changed — the run banner says `session-default` instead of `inherit`
- **An agent that sets no `effort:` key showed `inherit` in its banner**, which names the mechanism rather than telling the reader what the agent is running at. The 11 agents in `reasoning`, `backend-exec` and `frontend` now show `session-default`; the 6 carrying `effort: low` are unchanged
- **Showing the resolved level was rejected, not overlooked.** The session's effort is not knowable at render time, and `skills/shared/model-identity/SKILL.md` forbids an agent from resolving its own identity at runtime — so the fix is a clearer label for the same semantics, not new information
- **The label is hyphenated on purpose.** `helpers/agent-lint.sh` strips spaces from the banner cell before comparing, so a two-word label would have to be matched as `sessiondefault` and would read like a typo to whoever touches that check next
- Propagated to `helpers/agent-lint.sh`, `skills/shared/model-identity/SKILL.md`, `CLAUDE.md`, `docs/providers.md`, and the `render_run_banner()` fallback in `scripts/lib/render_provider.py`. `inherit` stays in prose describing the **frontmatter** mechanism, where inheritance is still the accurate word

### Fixed
- **The `CLAUDE.md` run-banner example showed a third value**, an em dash, while every agent showed `inherit`. It is now aligned with the 11 agents it documents

### Added — why `qa-specialist` takes low effort and the reviewers do not
- **`agent_effort` carried a note for the agent it excludes (`security-specialist`) but none for the one that looks like it should have been excluded too.** `_why_qa_specialist` in `scripts/lib/tiers.json` records the dividing line: not whether the role inspects code, but whether the agent is **handed what to check**. QA validates observable behavior against acceptance criteria written before it ran; review and security audit exist to surface what nobody wrote down, and that exploration is exactly what `low` cuts
- The same test is summarized in `CLAUDE.md` next to the `agent_effort` description, so it is applied before adding an agent to the map rather than after

## [2.23.0] - 2026-08-01

### Changed — versioning policy now describes what the repo actually does
- **"Breaking changes (agent behavior changes, removed skills) → major" was never applied literally.** Read as written it makes nearly every release a major; in practice `v2.20.2` shipped a new mandatory emission for all 17 agents as a **patch** and `v2.21.0` changed how five specialists reason as a **minor**
- `CLAUDE-md/versioning.md` now spells out the three tiers with the real tags as examples, and states the test that decides a major: **does an existing installation behave differently after an update without its user asking?** Changed values in `preferences-defaults.json` do not qualify on their own, because an existing `preferences.json` is never rewritten

### Changed — default `preferences.json` values (fresh installs only)
- **`language` `en` → `pt-BR`, `auto_update` `false` → `true`, `worktree_active` `false` → `true`, `telemetry` `false` → `true`** in `scripts/lib/preferences-defaults.json`. These apply **only to a `preferences.json` that does not exist yet** — an existing file is still never rewritten, and neither is `credentials.local.json`
- **The installer still asks.** The language prompt now defaults to `[pt-BR]`, and the telemetry consent gate is unchanged: no terminal, `DEVTEAM_NONINTERACTIVE=1`, `n`, or 60s of silence all still write `telemetry: false`. Silence is still not consent

### Fixed — the default schema had drifted across five copies
- **`qa_browser` was missing** from the no-python3 fallback heredoc in `install.sh`, which also hardcoded `worktree_active: false` independently of the schema
- **`telemetry` was inverted** between `skills/shared/user-preferences/SKILL.md` (`true`) and the canonical file (`false`)
- **The health check validated a stale 9-field list**, silently passing files missing eight fields. It now reads the required set from `preferences-defaults.json` instead of hardcoding it
- **`skills/shared/project-context/SKILL.md` hand-wrote a 12-field copy** in its first-run path. It now copies the canonical file rather than retyping the JSON
- **`CLAUDE.md` now names the canonical file and lists every mirror** that cannot read it, so the next key change touches all of them

### Fixed — a backfill could switch telemetry and auto-update on without consent
- **`telemetry` and `auto_update` are now `CONSENT_KEYS`.** When either is absent from an **existing** `preferences.json`, both `install.sh` and `scripts/hooks/session-start.sh` write `false` rather than the schema's `true`. That file's owner never saw a prompt for a field added after they installed, so an absent key means "no"
- **This resolves a disagreement `CLAUDE-md/preferences.md` had recorded as an open question.** The fail-closed read path in `telemetry-guard.sh` treats a missing key as disabled, while the backfill would write the schema default and flip it to enabled at the next session start. The fix was the backfill, not the schema value — a fresh install should still default to enabled, subject to the prompt
- **The legacy `.auto-update` flag file still wins.** An install carrying it opted in explicitly, so the consent guard does not read its missing `auto_update` key as a revocation

### Fixed — an orchestrator could report spawns that never happened
- **Observed in the wild:** a `software-architect` run reported spawning `test-author` and `frontend-test-specialist` and said it was "waiting on the consolidated summary", while the UI showed no running task — no side panel, no animated logo, no pulsing bullet. `test-author` **does not exist** in this repo. Nothing had been spawned; the narration was invented
- **`skills/architecture/orchestration/SKILL.md` gained a `## Spawn Integrity` section** with three ordered checks: (1) **preflight** — if the Task tool is not in your tool list, stop and say so; never describe what the subagents would have done, which matters most for a nested orchestrator that may not have the tool at all; (2) **name validation** — `subagent_type` must appear verbatim in the Agent Roster, never inferred from the role; (3) **evidence** — a subagent's run banner arrives only in its final message, so no banner returned means it did not run
- **The consolidated-summary template was inviting the failure.** `### Agents spawned` / `[list of agents and what they did]` asks for a list from memory and accepts one written by an orchestrator that spawned nobody. It is now a table whose Model column is filled from the **returned** banner, with `NOT RUN` for any agent that returned none — and an all-`NOT RUN` result must be stated as the headline, not buried
- **`helpers/agent-lint.sh` now validates the roster against `agents/`** in both directions: a row naming a nonexistent agent, a row whose tier contradicts the agent's frontmatter, or an agent missing from the roster entirely (with `software-architect` and `setup-assistant` exempt — the orchestrator itself and the user-invoked onboarding agent). Verified against all three failure modes rather than assumed
- **Fixed the drift this check immediately caught:** the roster listed `backend-test-specialist` as tier `repetitive`, contradicting both its frontmatter and the explicit rule in `CLAUDE.md` that test authoring is not low-judgment work

### Fixed — subagents ran the full test suite despite `scoped-test-execution`
- **The rule was opt-in and reached 5 of 17 agents.** Nothing instructed a full-suite run; the leak was by omission. `frontend-developer`, `database-specialist`, the three reviewers and `software-architect` never loaded the skill
- **It is now part of the Foundational Rule.** `skills/shared/project-context/SKILL.md` carries a `## Test Execution — Scoped by Default` section, so every agent reaches it through the skill it already loads first. Fixing this centrally, rather than in twelve agent bodies, also kept `devops-specialist` (at the 211-line ceiling) from needing to grow
- **Orchestrators were propagating the problem.** `skills/architecture/orchestration/SKILL.md` now forbids passing "run the tests" unqualified into a spawn prompt, or instructing a full-suite run unless the user asked for one this session
- **Where the rule already existed, it was a checkbox on line ~157** of a 200-line body — passive, and read last. The two agents phrasing it that way (`backend-developer`, `mobile-developer`) now use the imperative "load before invoking any test runner" form that the compliant agents already used
- **The CI carve-out is explicit.** This governs local runs only; a pipeline still executes 100% of the suite and must never be narrowed to satisfy the rule

## [2.22.2] - 2026-07-31

### Fixed — the v2.22.1 compliance measurement was wrong, and so was the diagnosis it rested on
- **The real opening-banner rate is 14 of 16, not 13 of 13.** v2.22.1 classified every no-banner subagent transcript as a generic inline spawn by reading its prompt text (`You are implementing **Wave 1** of…`) instead of the `subagent_type` that produced it. Correlating each transcript with its spawning `Agent` tool call shows two of those were **dev-team agents that failed to emit**: `frontend-developer` and `database-specialist`
- **Both misses share a shape:** they were spawned *by another agent* with a long, directive task prompt, and their first action was to start the work (`Now let's write the core modules.`). The same pressure that loses the closing banner after a long task also loses the opening one when a strong task prompt arrives up front. `skills/shared/model-identity/SKILL.md` now says so explicitly
- **The v2.22.1 fix is unaffected** — it targets the closing banner, which was and remains 0 of 6. It does not address these two opening misses, which fail for a different reason
- **Corrected in `CHANGELOG.md`, `CLAUDE.md` and the model-identity skill.** The v2.22.1 entry keeps a pointer to this one rather than being silently rewritten
- **Method note worth keeping:** a subagent's prompt text says nothing about which agent definition ran it. Attribute transcripts through the `subagent_type` on the spawning `Agent` call, or the numbers are guesses

## [2.22.1] - 2026-07-31

### Fixed — the closing run banner from v2.20.2 was never actually emitted
- **Measured against live sessions, not assumed.** Across `navicms` and `site-prefeituras` on v2.22.0: the opening banner appeared in **14 of 16** dev-team agent runs, and the closing one in **0 of 6** runs that produced more than one message. Runs of 2, 3, 4, 6, 13 and 22 messages all opened with the banner and none closed with it; `Ran on:` appeared nowhere. (This line originally read "13 of 13" — see v2.22.2 for why that was wrong)
- **The v2.20.2 wording was not the problem — its position was.** Stating the requirement in `## Model Identity` at the top of the body means it has to survive the entire task; after a 22-message run it is long gone. Agents now carry a **`## Before You Finish`** section as the last thing in the body, so the requirement is the last instruction read before the summary is composed
- **`agent-lint.sh` enforces both presence and position**, because a section that works by recency stops working the moment someone appends another one below it. Adding a section to an agent now means adding it *above* that one
- **Earlier "success" readings were false positives.** Three runs looked compliant because the banner appeared in both the first and last message — they were single-message runs where those are the same text. Only runs with a genuinely separate summary test this
- **`helpers/size-limits.sh`: agent ceiling 205 → 211**, the exact size of the now-11-line mandatory model-identity boilerplate. The comment states the rule that survives this: raise it only for a new block required of every agent, by exactly that block's size, and never to make one long agent fit

## [2.22.0] - 2026-07-31

### Changed — the five specialists now run at low effort on opencode and Codex too
- **`agent_effort` entries gained `codex` and `opencode` keys.** v2.21.0 scoped the override to `claude`, leaving the same five agents on their tier defaults elsewhere; they now drop to `low` on all three providers. `qa-specialist` renders `variant: low` on opencode and `model_reasoning_effort = "low"` on Codex, against tier defaults of `default` and `medium`
- **A provider omitted from an entry still falls back to its tier level**, so the map can be rolled out one provider at a time — that is what made this a two-step change rather than a rewrite
- **`security-specialist` remains excluded** and keeps its `reasoning` tier level: `high` on both opencode and Codex
- Both values were checked against the contract's allowed sets before landing — `low` is in `CODEX_EFFORTS` and in the opencode effort set, and `check_tiers_completeness` validates column presence per tier rather than the rendered effort, so a per-agent override does not conflict with it

## [2.21.0] - 2026-07-31

### Added — per-agent effort overrides, and `low` on five specialists
- **New `agent_effort` map in `scripts/lib/tiers.json`**, keyed by agent name then provider, resolved ahead of the tier-level `effort`. Effort tracks how much a role needs to *reason*, which does not always follow the tier that picks its model — so it could not be expressed in a tier→effort map alone
- **`effort: low` on `backend-test-specialist`, `frontend-test-specialist`, `database-specialist`, `devops-specialist` and `qa-specialist`.** These roles carry detailed instructions and work largely to spec, so the extra exploration higher effort buys does not pay for itself
- **`security-specialist` is deliberately excluded, and the reason is recorded in `tiers.json` next to the map.** Low effort means fewer, more consolidated tool calls and less exploration before answering; in a security audit that exploration *is* the product, and cutting it is how a finding goes unreported. The exclusion is a decision, not an oversight — the note is there so the next person to notice the gap does not "fix" it
- **Scoped to the `claude` column.** opencode and Codex keep their tier-level effort — `qa-specialist` still renders `variant: default` on opencode
- **`agent-lint.sh` resolves the same precedence** and fails both on a mismatched effort and on an effort set where neither the agent nor its tier defines one. The lookup keys on the filename stem, which is the name the renderer uses, so the two cannot disagree

## [2.20.2] - 2026-07-31

### Fixed — the run banner never reached the main conversation from a background subagent
- **A subagent returns only its summary; everything before that stays in its own context.** The banner was emitted once, opening the agent's first response, so it reached the user only while the agent ran in the *foreground*. Claude Code runs subagents in the **background by default from v2.1.198**, which turned the banner into something visible only by opening the agent's transcript via `/tasks` — defeating the point of having one
- **Agents now emit the banner twice**: opening the first response, and closing the summary they hand back, under a `**Ran on:**` heading. The second emission is the load-bearing one — it is the only one that lands where the user is actually reading
- **Still exactly twice.** Not after every tool call and not between phases: those intermediate messages never leave the agent's context, so a banner there is pure noise
- This was a design gap in v2.20.0, not a regression. On Claude Code 2.1.140 and earlier the foreground default masked it; the failure would have appeared silently on upgrade

## [2.20.1] - 2026-07-31

### Fixed — Claude Code does support per-subagent effort; v2.20.0 said it did not
- **The claim was checked against the docs and was wrong.** `tiers.json`, `CLAUDE.md`, `docs/providers.md` and the model-identity skill all stated that Claude Code has no effort concept, and the run banner printed `—` in the Effort column. Claude Code accepts an `effort:` frontmatter key on subagents (`low` … `max`)
- **`repetitive` now sets `effort: low`** — bounded, low-judgment work where the saving is unambiguous, on top of the Haiku move. **No other tier sets it**, deliberately: the key *overrides* the session's effort level, so setting it everywhere would silently undo a user who lowered effort for cost or latency. Omitted means the agent inherits the session, which is the right default
- **The banner's Effort column now reads `inherit`** on tiers that set none, instead of `—`, which is what the agent actually runs at
- **`agent-lint.sh` guards the new key in both directions:** an agent whose tier defines an effort must carry it and match, and an agent whose tier does not must not carry one at all

### Fixed — a `set -o pipefail` interaction that made the linter exit silently
- **`grep` returning 1 inside a command substitution killed the whole script.** `effort:` is absent on 16 of 17 agents, so `effort_fm=$(… | grep -E "^effort:" | …)` failed the pipeline, `set -e` fired, and the linter exited 1 having printed nothing — no findings, no error, no clue
- **The same latent bug sat in the banner lookup.** An agent with no `<!-- run-banner -->` block would have crashed the linter instead of reporting the missing block — the exact condition that check exists to catch. Both now end in `|| true`

### Verified — model aliases are accepted by Claude Code
- Confirmed on two independent sources: the subagent frontmatter reference (`sonnet`, `opus`, `haiku`, `fable`, a full model ID, or `inherit`), and the installed 2.1.140 binary, which carries the `opus` / `sonnet` / `haiku` / `inherit` literals. `fable` is **absent** from that build, which reinforces the earlier decision to keep it out of the tier map
- **Documented two ways the banner can be out of step with reality.** The frontmatter `model:` is only the third source Claude Code consults, after `CLAUDE_CODE_SUBAGENT_MODEL` and any per-invocation `model` parameter; and an org `availableModels` allowlist makes it silently fall back to the inherited model. The banner reports configured intent, not the runtime's final choice

## [2.20.0] - 2026-07-31

> **Action required if you maintain a custom agent.** The authoring rule was "**No `model:` key**"; `model:` is now required and must equal `tiers.json[<tier>].claude`. Any agent authored against the old rule fails `helpers/agent-lint.sh` on the next run — including from the `Stop` hook. Add the key (`reasoning` → `opus`, `backend-exec` / `frontend` → `sonnet`, `repetitive` → `haiku`) plus the `<!-- run-banner -->` block; the lint message names the expected value. Released as a minor rather than a major despite the agent-behavior change, so this note is the migration signal.

### Added — subagents now actually switch models on Claude Code (behavior change)
- **The tier system was inert on Claude Code.** `render_agent_claude()` is the identity case and `install.sh` symlinks `agents/` into `.claude/agents/dev-team/` without ever invoking the renderer, so the resolved model was computed and then discarded. Every subagent ran on the session's model — `software-architect` (`reasoning`) and `technical-writer` (`repetitive`) were indistinguishable. Only opencode and Codex had per-tier model selection
- **Agents now carry a `model:` frontmatter key** alongside `tier:`. It is a *checked mirror* of `tiers.json[<tier>].claude`, not an independent value — Claude Code reads it directly from the symlinked source, which is the only channel available when nothing is rendered at install time
- **The `claude` column holds aliases now** (`opus` / `sonnet` / `haiku`) instead of pinned ids. The pinned ids had already drifted a generation behind (`claude-opus-4-7`, `claude-sonnet-4-6`); aliases track the current model of each family and do not go stale on a model launch
- **New mapping, chosen for cost/quality/latency:** `reasoning` → `opus`, `backend-exec` / `frontend` → `sonnet`, `repetitive` → `haiku`. The material change is `repetitive`, which was paying Sonnet rates for doc generation and now runs on Haiku at roughly a third of the cost
- **`backend-test-specialist` moved from `repetitive` to `backend-exec`**, matching `frontend-test-specialist` in `frontend`. The two had been asymmetric; the asymmetry only became expensive once `repetitive` meant Haiku, since authoring backend tests is not low-judgment work. `repetitive` now holds `technical-writer` alone
- **Three copies of the mapping, one guard.** `helpers/agent-lint.sh` re-derives the map from `tiers.json` on every run and fails if `model:` or the run-banner row disagrees with it, in either direction. `model` is now in `REQUIRED_FIELDS`
- **Rejected alternative:** having `render_agent_claude()` inject the model and `install.sh` copy instead of symlink. That breaks the byte-identity assertion in `check_claude` (`.github/scripts/ci/provider/_contract.py`), requires `update.sh` to re-render, and changes what `fix-symlinks.sh` and the health-check's symlink category test. The mirrored key achieves the same result with none of that blast radius

### Added — every agent opens with a run banner, on all three providers
- **`skills/shared/model-identity/SKILL.md` now emits a table** (agent, tier, model, effort) rather than a one-line blockquote, and each agent body carries its own values in a `<!-- run-banner -->` block inside `## Model Identity`
- **The banner is resolved at render time, not runtime.** `render_run_banner()` rewrites the Model and Effort cells for opencode and Codex; the source copy holds Claude's values because Claude is the identity case. Agent and Tier cells are provider-agnostic and pass through
- **This replaces a runtime resolution procedure that was wrong by construction.** The skill used to tell each agent to detect the provider by directory presence — checking `.opencode/` *before* `.claude/` — and then read `tiers.json` itself. A Claude project that later ran `install-opencode.sh` (a flow the framework explicitly supports) would report opencode's model on every Claude agent. It also cost a file read on every single agent invocation
- **`helpers/size-limits.sh`: agent ceiling 200 → 205.** The banner adds a fixed 5 lines to all 17 agents; six were pushed over. The content budget is unchanged at 200 — the comment in the script says so, and says not to raise it again to fit a long agent
- **Note for whoever extends `agent-lint.sh` next:** the first draft of the `tiers.json` lookup used `f"{tier}\t{entry[\"claude\"]}"` — a backslash inside an f-string expression, which is a `SyntaxError` — behind a trailing `|| true`. The map came back empty and the check silently passed everything. It was caught only by introducing drift on purpose and noticing that two of the three expected errors fired. Never let a `|| true` cover a snippet whose failure mode is "the check does nothing"; the guard now reports an unreadable `tiers.json` as an error instead of skipping

### Fixed — the shellcheck gate now passes on the tree it was promoted against
- **`helpers/orphan-skill-scan.sh` had `2>/dev/null` in the middle of a `find` expression**, before `-exec … -print`. It worked — the shell strips the redirect and applies it to `find` — but it read as a per-action redirect and was one edit away from becoming one. Moved to the end
- **Three `# shellcheck source=` directives used script-relative paths**, which resolve to nothing when CI runs `shellcheck -x` from the repo root. The unresolved source hid the guard's use of `PREFS_FILE`, so each `SC1091` also produced a bogus `SC2034` — nine findings from one cause. The paths are now repo-root-relative, the form `scripts/update.sh` already used, and in two of the three the directive moved below the `[ -f … ] || exit 0` guard, since a directive separated from its `.` line is not attached to it
- **`_telemetry_enabled` is now called with `"$PREFS_FILE"` at all four call sites.** Behaviourally identical (`${1:-${PREFS_FILE:-}}`), but it turns an implicit dependency on a global into an argument, which is what keeps the `SC2034` class from returning if a source path ever breaks again
- **`SC2317` and `SC2329` are both disabled on `uc_setup_http`** — the unreachable-function check was renumbered between shellcheck releases, and CI runs an older build than a current local install
- **Note for whoever promotes the next advisory check:** this gate was flipped to blocking in `c7535b7` with the note "the tree is clean". It was not, and `main` stayed red until this fix. Run `bash .github/scripts/ci/01-lint.sh` — not the individual helpers — before promoting

## [2.19.0] - 2026-07-31

### Changed — agents run scoped tests, never the full suite (behavior change)
- **New canonical skill `skills/shared/scoped-test-execution/SKILL.md`.** When finishing a task, an agent now runs only the tests covering the code it touched plus that code's direct dependents. The project's full suite is left to CI, or to the user running it manually
- **One exception, and only one:** an explicit user request in the session ("run the whole suite"). Suite speed, refactor width, changes to shared code, a failing scoped test, a release or a merge do **not** authorize a full run. An ambiguous request ("make sure nothing broke") resolves to the scoped run plus an offer, never to escalation
- **The `< 60 s` fast-suite criterion in `/devteam:commit` is gone.** Step 4.5c used to run `npm test` / `pytest` / `go test ./...` / `make test` whenever the suite was believed to be fast; it now delegates to the skill and runs only what covers the staged files
- **`/devteam:refactor` no longer tells `qa-specialist` to run the full suite** during the quality gate
- **Definition-of-Done lines updated** in `backend-developer`, `mobile-developer` and `skills/shared/frontend-done-checklist` — "Test suite passes" became "Tests covering the change pass". `backend-test-specialist`, `frontend-test-specialist` and `qa-specialist` load the skill before executing any test command
- **No gate was weakened:** a failing scoped test still blocks the task, CI pipelines still execute 100% of the suite, and what agents *write* is still governed by `skills/testing/test-strategy/SKILL.md`

### Changed — telemetry now requires explicit consent (behavior change, action may be required)
- **Anonymous telemetry defaults to DISABLED.** It is enabled only when the installer could reach a terminal *and* the user actively accepted the prompt. Previously the value was pre-set to `"telemetry": true` and the consent prompt was gated behind `[ -t 0 ]` — which is false under the documented `curl … | bash` install, because stdin is a pipe. The prompt therefore never appeared on the primary install path while telemetry was already on, contradicting the opt-out consent both READMEs advertised
- **The interactivity test is now "can we open `/dev/tty`"**, not `[ -t 0 ]`, so the prompt is actually shown on the `curl … | bash` path. Pressing Enter still accepts — the opt-out model survives wherever the prompt is genuinely reachable
- **A 60-second timeout or an EOF counts as declining.** Silence is not consent
- **`DEVTEAM_NONINTERACTIVE=1` forces the silent path** (CI, container image builds, automated provisioning) — no prompt, telemetry left off
- **The read path fails closed to match.** `_telemetry_enabled` was defined three times across `scripts/helpers/telemetry-send.sh`, `stop/05-telemetry.sh` and `pre-tool-use/02b-telemetry.sh`, and a missing or unreadable `preferences.json` used to resolve to *on*. It is now a single definition in the new **`scripts/lib/telemetry-guard.sh`**, and a missing file, an unreadable file, a missing `telemetry` key, or no `python3` all resolve to *off*. A consumer that cannot source the guard must also skip sending
- **Existing `preferences.json` values are untouched** by an update. A **legacy file missing the `telemetry` key now resolves to off** on the read path. Note the remaining seam: `scripts/lib/preferences-defaults.json` still carries `"telemetry": true`, so the session-start backfill will write `true` into such a legacy file on the next session — documented in `CLAUDE-md/preferences.md` until the default is flipped
- **`PRIVACY.md` corrected on two counts** — it described a pure opt-out model (now a consent table matching the installer), and it named the PostHog **EU** region while the code has always posted to `us.i.posthog.com`. The document now states the US region, and mentions `DEVTEAM_POSTHOG_ENDPOINT` for self-hosted instances
- **PostHog key comment disambiguated.** Two adjacent comments claimed the embedded key was both intentionally public and a placeholder to replace before release. It is a full-length `phc_` project *capture* key — write-only ingestion, cannot read, query or export. The stale TODO referred to a literal placeholder that no longer exists

### Fixed — install, update and rollback lifecycle
- **Fresh installs were broken.** A genuinely clean install died at Step 2b: `user-data/` does not exist in the tarball, so the credentials heredoc failed and `set -e` exited 1. Reproduced against the unmodified original; fixed with `mkdir -p`
- **The install swap could destroy an existing installation with nothing to restore from.** `rm -rf` preceded each `mv`: if the first move failed the existing install was already gone, and if the second failed, `user-data/` — preferences and session summary — survived only in an unadvertised `mktemp` directory. Replaced with a **stage-aside-swap**: build the new tree as a sibling, rename the current one aside, rename the new one in, delete the aside copy last. Both critical steps are same-filesystem renames, and an `EXIT` trap restores the aside copy if the script dies between them. Also corrects a comment claiming the rename kept the running script alive — `update.sh` executes from inside the tree being replaced
- **Download failures reported a single generic message.** stderr from all three fetches went to `/dev/null`, so TLS errors, a 404 on a bad tag, proxy failures and rate limits were indistinguishable on the sole install entry point. The cause is now printed, on the failure path only
- **`chmod` had drifted past three shipped subtrees** (`hooks/lib`, `scripts/helpers`, `scripts/lib`) because it enumerated four directories by hand. Replaced with a recursive `find`, so it cannot drift again
- **Update integrity.** `update.sh` piped an unverified download into `bash`. There is no release workflow and no published checksum, so authenticity is not achievable here and is **not** claimed. What is now true: the installer is fetched from the **same pinned ref** as the payload rather than a moving `main`; the payload is verified before `bash` sees it (non-empty, size floor, shebang, project markers, `bash -n` parse — which catches truncation); and a SHA-256 is checked when `DEVTEAM_INSTALLER_SHA256` or a published digest exists, with a mismatch aborting. The file header states plainly that this does not defend against a repo-write attacker, who controls both files
- **New `scripts/lib/installer-fetch.sh`** — `rollback.sh` duplicated `update.sh`'s HTTP detection, GitHub coordinates and fetch sequence byte for byte. Extracted into one shipped library, now also used by the unattended auto-update hook path

### Fixed — repository tooling that silently did nothing, or the wrong thing
- **`orphan-skill-scan.sh` no longer deletes.** Its auto-fix ran `sed "/$ref/d"`, removing the *entire line* containing a broken skill reference — on a routing-table row that took the detection signals with it, silently, unattended, on every Stop. Observed live: moving the `jquery` skill destroyed its row in `frontend-developer.md`. It now **repairs** the path when the skill can be located unambiguously by basename, and **reports** anything it cannot resolve instead of removing it
- **`orphan-skill-scan.sh` no longer counts a narrative mention as a load**, which was producing an unresolvable standing finding on `software-architect`. The genuine finding (`migration-v1-to-v2` had no agent reference) still reported, and is now resolved
- **`archive-index.sh` was a guaranteed no-op**, not merely unwired: its parser matched `### YYYY-MM-DD` while the index uses `## YYYY-MM-DD`, so it found zero sections and would have reported "nothing to archive" forever — the documented 90-day rotation could never have run even once triggered. Both `awk` passes also mishandled nested category headings; removal would have truncated the file to EOF. Rewritten and verified against a sandboxed copy of the real index: correct quarter routing, entry count conserved, idempotent, with a trustworthy `--dry-run`
- **`check-fingerprint-uniqueness.sh` now scans the archive files too.** Scoped to a single file, this blocking gate would have silently degraded from a global to a per-file guarantee the moment rotation ran
- **`orphan-template-scan.sh` now checks resolvability, not mention.** It surfaced 6 references using bare `templates/…` paths that resolve only inside this repository, not from an installed project root; `runbook-template.md` had zero resolvable references and was previously reported healthy. All template references now use the installed `.dev-team-agents/templates/…` form that `new-adr.sh` already proved
- **`check-codex-compat.sh` aborted with an unbound variable** when run with no arguments, contradicting its own usage line

### Fixed — skills
- **`discovery-mode` shipped two real bugs in a snippet models transcribe verbatim.** The acquire block returned before the staleness check could ever run, so a stale lock blocked discovery permanently; and the check used GNU-only `date -d` with `|| echo 0`, which on macOS made every lock look stale and **deleted it unconditionally** — the exact opposite of the intent, on a large share of installs. Both fixed with `find -mmin`, verified across GNU, BSD and dash
- **`architecture-awareness` contradicted the stack-agnostic core rule** at the one place every coding agent reads on every spawn: it enumerated frameworks and bundlers with no section gate, so `backend-developer` received SPA advice and `mobile-developer` received two browser sections that do not apply. Rewritten as structural signal-to-model tables with a routing gate and a mobile section that voids the DOM rules
- **`mobile/ios` and `mobile/android` stacked instead of replacing.** Each opened by loading the very reference the agent's routing table already loads — 507 lines for a cross-platform task. Each now declares itself the engineering half and defers the design half
- **`reviewer-base` restated a strict subset of the SonarQube detection signals**, silently missing two detection paths. It now delegates to that skill's own table
- **`security-checklist` asserted the security/QA overlap** rather than partitioning it. It now carries an explicit ownership boundary with a cross-boundary reporting protocol
- **Integration skills audited before the inlined agent copies were deleted.** Kong's `strip_path` rule lived only in `references/consumers.md`, so removing the agent copy would have reference-gated a critical rule; none of SonarQube's four developer rules existed in the skill at all. Supabase and `async-jobs` each gained one rule. Nothing was lost in the extraction

### Added
- **`/devteam:setup`** — `commands/setup.md` gives `setup-assistant` the slash-command entry point every other agent already had. Detects `FIRST_RUN` vs `REFRESH` from the presence of `docs/project.md`, reports the mode, and delegates the full flow. Registered in `scripts/lib/commands.json` with `plan_gate: required`
- **`skills/architecture/llm-integration`** — embeddings, retrieval, prompt versioning, evaluation, and an 11-row failure-mode table covering prompt injection and PII. The repo had no such skill; its only pointer, in `db-comparison`, routed pgvector questions to a multitenancy skill
- **`skills/testing/load-testing`** — load profiles, SLO-derived thresholds and percentile interpretation, with an explicit boundary against `performance-budgets`. Loaded by `backend-test-specialist`
- **`skills/testing/frontend-hook-tests`** and **`skills/testing/decoupled-frontend`** — React `renderHook` / Vue `withSetup` recipes, and MSW handlers, state coverage and selector priority, extracted from `frontend-test-specialist`
- **`skills/devops/infrastructure-sizing`** and **`skills/security/dependency-audit`** — both were stack-prescriptive at source and were rewritten to preserve the judgment while dropping the prescription: sizing is capability tiers T0–T3, scanner selection is a lockfile-signal table where exactly one row applies. Product names survive only as labelled examples
- **`skills/architecture/orchestration`** and **`skills/architecture/architecture-docs`** — extracted from `software-architect` to bring it under the line cap
- **`skills/legacy/`** — new skill category for legacy-codebase survival material. `jquery` moves here from `ui-libraries`; its content is survival guidance, not component-library reference
- **New Stop sub-scripts** — `03b-fingerprint-uniqueness.sh` (static validation; exits 2 so the finding reaches the session instead of arriving later as a red build) and `99b-archive-index.sh` (cleanup tier, must run after every check that reads the fingerprint bank, gated by a daily stamp since rotation is time-based). Both degrade silently where `helpers/` is absent, as it is in every installed project
- **`DEVTEAM_HOOK_DEBUG`** — set it to trace which hook sub-scripts ran, which were skipped, and with what exit code

### Changed — hooks
- **Both dispatchers now require the documented `NN-name.sh` / `NNx-name.sh` filename pattern** and skip anything that does not match. They previously globbed every `.sh` in their directory, so a draft or a renamed `.bak` executed on every Stop or every tool call. Chosen over an allowlist (no second registry to drift) and over an opt-out marker (fails open). All current sub-scripts match
- **`pre-tool-use/02-telemetry.sh` renamed to `02b-telemetry.sh`.** Two sub-scripts shared the `02-` prefix with order decided only by an alphabetical tiebreak; `02-graphify-hint.sh` keeps its number as the externally referenced one
- **Change gates.** `02b-orphan-template-scan` was the only Stop sub-script with no gate, running a full recursive scan across four trees on every Stop including purely conversational ones. `05-telemetry` ignored the dispatcher's no-changes flag, queueing a `session_end` for every empty turn. Both now honour it; `05` keeps the flush (it is TTL-gated and the only delivery path for events queued by PreToolUse) and suppresses only the event
- **Hot path.** `01-check-updates` forked `python3` to read the update interval *before* its own TTL early-return, so the 24h cache could never prevent the fork — on a hook that runs on every tool call. The interval now comes from a sidecar cache invalidated with `[ prefs -nt cache ]`, a bash builtin. Measured: cold run 1 fork, hot run 0 subprocesses
- **`01-check-updates` decomposed** from a 209-line monolith into a 79-line orchestrator over the new **`scripts/hooks/lib/update-check.sh`**, which also fixes a pre-existing trap leak where the auto-update `EXIT` trap replaced the temp-file trap
- **Auto-update integrity.** `uc_perform_auto_update` piped an unverified download from a moving ref straight into `bash` — on the *unattended* path. It now delegates to `scripts/lib/installer-fetch.sh` for ref pinning and payload verification, and **skips the upgrade entirely** if that library is absent rather than falling back to an unverified fetch
- **Git state deduplicated.** `stop.sh` computes the touched-path set once and exports it via the new **`scripts/hooks/lib/touched-paths.sh`**; sub-scripts `02`, `02b`, `03` and `03b` no longer each re-run identical `git status` / `git log` invocations. Four forks removed, and the sub-scripts still work standalone
- **Notifier tips moved out of the script.** The 45 inline tip strings now live in `scripts/hooks/stop/tips/tips.{en,pt-BR,es}.txt`, so the notifier reads **one** locale after the daily gate instead of parsing all three on every Stop. Adding a locale is one file plus one `case` arm

### Changed — agent and command authoring standards
- **Agent frontmatter is `name` + `description` + `tier`.** `CLAUDE.md` still mandated the `model:` and `tools:` keys that the multi-provider port removed — following the canonical doc produced an agent that failed CI. The standards block now documents the four valid tiers, points at `scripts/lib/tiers.json` as the canonical tier → model id map, and drops both the Haiku note (no tier resolves to Haiku on any provider) and the obsolete tools-order rule
- **All 17 agents are within the 200-line cap for the first time** — from 11 violations to 0, and `agents/` from ~3,900 to 3,100 lines. `software-architect` 372 → 185, `frontend-test-specialist` 266 → 180, `backend-developer` 265 → 167, `setup-assistant` 244 → 195, `devops-specialist` 243 → 198, `security-specialist` 240 → 198, `frontend-developer` 236 → 196, `code-reviewer` 233 → 185, `qa-specialist` 227 → 196, `backend-reviewer` 209 → 194, `mobile-developer` 203 → 173
- **`helpers/size-limits.sh` now passes strict with no flag** — 17/17 agents, 25/25 commands and every `SKILL.md` within their caps. `commands/learn.md` (229 → 194) was the last file over any declared limit
- **The Foundational Rule is delegated, not inlined.** 15 agents carried the same 12-item context list — 384 duplicated lines fleet-wide. All 17 now delegate to `skills/shared/project-context/SKILL.md` in one line and keep only genuinely role-specific additions
- **Directives with a canonical home were deleted rather than paraphrased**: the project-rules-override sentence (14 copies) lives in `project-context`; the docs-sync closing paragraph (13 copies, already drifted into two variants) is now a **Task Closure Rule** in `skills/shared/docs-sync/SKILL.md`; the comments-policy routing parenthetical (8 copies) is in that skill's Conditional Section Loading table; the SonarQube detection triple (11 copies) is in `project-context`; the token-efficiency load line, drifted into nine wordings, is now one. The TODO/FIXME reviewer bullet, triplicated in two diverging variants, is gone entirely — `comments-policy` already owns the rule and all three reviewers load it
- **`## Worktree Isolation` now delegates.** The decision cascade was restated in all 8 coding agents (~15 lines each) and drifted between them. Agents point at the canonical cascade in `CLAUDE.md` and at `skills/shared/worktree/SKILL.md`; the cascade itself is documented exactly once
- **`code-reviewer` matches its documented contract.** It shipped 10 structural review categories while `CLAUDE.md` says the router coordinates rather than duplicates specialist checks. Nine were covered by the specialists and were removed; the three that existed only here — running the linters, cross-cutting silent bugs, static-state-vs-injection — survive as Router Responsibilities. Its 15-item Foundational Rule, which mixed five conditional loads into the mandatory list, is now split
- **Stack-prescriptive agent bodies moved to skills** — `security-specialist`'s nine-scanner command block, `backend-developer`'s eight blocks of inlined integration rules, `devops-specialist`'s Kubernetes/Nginx/Datadog decision framework, `frontend-test-specialist`'s hook recipes and decoupled-frontend material, `backend-test-specialist`'s five-language coverage matrix, `setup-assistant`'s Docker Compose probe (now in `stack-detection`, whose consumer is every agent rather than devops alone). `frontend-developer`'s data-fetching and security rules and `frontend-reviewer`'s type-safety criteria were rewritten framework-neutrally, with identifiers demoted to examples
- **`setup-assistant`** merges its duplicate Immutability Warning headings, delegates its bundled Health Check and Update Manager roles to the procedures that already exist for `/devteam:health-check` and `/devteam:update`, and gains a trigger for the `migration-v1-to-v2` skill, which had no consumer despite defining what v2 is
- **`product-analyst`** loads the 237-line `backlog-template` only when producing backlog output, and its tracker section gained an explicit fallback instead of silently handling two of the five trackers the installer advertises
- **Quiz-first Rule enforced across `commands/` too.** Seven live violations were found, not the two previously reported — the linter only ever scanned `agents/`, so `commands/` had never been checked, and its regex only matched yes/no forms. Fixed in `refactor`, `audit`, `commit` and `pr`; `refactor` and `audit` now load `interaction-patterns`
- **Command preambles collapsed to one line.** The `current-context` and `interaction-patterns` directives were two copy-pasted paragraphs across 20 files, now a single identical line (~35% shorter). The `.claude/agents/dev-team/` prefix, repeated 72 times, is declared once per file in the 15 files with two or more spawn references; the six single-reference files keep it inline
- **All six implementation commands now share an identical Session close step** — session-summary append with per-agent sub-headings, then commit and PR. Five of the six previously ended at the resolution message, leaving the working tree dirty with no terminus, while two others in the same family defined one. Only `learn.md` had mentioned session-summary at all
- **`commit.md` no longer restates the layered-commit table** it already loads from `conventional-commits`. Rows 8 (Config/CI) and 9 (Docs), which existed only in the command, were appended to the skill so nothing was lost
- **`plan-mode` no longer carries a second copy of the plan format** in box-drawing characters, which the repo's own `output-format` skill forbids. It loads `templates/plan-template.md`

### Changed — CI, validators and governance
- **CI push trigger narrowed to `main` + tags.** Concurrency alone cannot dedupe push-vs-PR because the two events carry different refs, so both runs survived. **Trade-off: a branch with no open PR no longer gets CI on push.** A concurrency group was added alongside
- **New `tag-name` job rejects tags outside `vX.Y.Z`.** Scoped to the tag-push event and reads only the ref just created, so the two existing malformed tags are never evaluated and are left in place
- **`agent-lint.sh` gained skill validators** — skill frontmatter `name` must equal its directory basename (the renderer resolves opencode skills by name while installers symlink by directory, so a divergence is load-bearing across providers; the single violator, `shadcn-ui` vs `shadcn/`, is fixed), skill names must be unique across categories, and the quiz-first check now catches multiple-choice prompts, not only yes/no variants. A skill-description length check (95-char budget) is included as an advisory warning; 21 descriptions currently exceed it
- **`size-limits.sh` now covers `commands/`** (limit 200, matching agents) — previously the only shipped content category with no size discipline
- **README-sync is now structural.** It compared heading counts and total lines, so a faithful translation of wrong data passed green. It now compares the **ordered heading skeleton** plus per-section fence, table-row, link and line counts, and discovers pairs instead of using a hardcoded list. This immediately caught real pre-existing drift: `docs/installation.pt-BR.md` was missing the entire "Windows: symlinks in a committed installation" subsection, now translated and inserted. The gate ships with **no known-drift exemptions**
- **Enforcement is now exactly two wrappers**, blocking and advisory, with the policy stated in-file and a `PROMOTE WHEN` note on each advisory — promotion is a one-word change once the subjects are clean
- **`CODEOWNERS` gains a default catch-all** so no future path lands unowned, plus explicit rules for the five missing skill domains, `helpers/`, `.github/` and the sync-governed doc pairs. The dead `workflows/` rule is removed

### Removed
- **`templates/backlog-template.md`** — no consumer ever referenced the file, and the same-named skill emits a different document shape, so wiring them together would have forced the skill to document a format it never produces

### Documentation
- **`docs/agents.md` / `docs/agents.pt-BR.md`** — the hand-maintained `Model` column was wrong for `technical-writer` (listed Haiku, resolves to sonnet) and `setup-assistant` (listed Sonnet, resolves to opus), and the pt-BR mirror had faithfully propagated both errors. The column is replaced by the agent's actual `tier`, with the provider mapping stated once below the table; the duplicate of `tiers.json` was the drift's root cause
- **`CLAUDE.md` File Structure** — previously omitted `helpers/`, `opencode/`, `user-data/`, `.github/`, `PRIVACY.md` and `CLAUDE-md/` (cross-referenced four times by `CLAUDE.md` itself), documented 5 of 15 scripts and 8 of 11 skill domains. Now complete and verified against the tree, including `skills/legacy/`, `scripts/lib/{installer-fetch,telemetry-guard}.sh`, `scripts/hooks/lib/{touched-paths,update-check}.sh` and `scripts/hooks/stop/tips/`. It also documents the two directories named `helpers` and their opposite packaging fates: root `helpers/` is stripped at install, `scripts/helpers/` ships and runs
- **`CLAUDE.md` hook maps** — Stop and PreToolUse convention sections now list `03b-`, `99b-` and `02b-telemetry.sh`, document the mandatory filename pattern both dispatchers enforce, and record the `DEVTEAM_NO_CHANGES` / `DEVTEAM_TOUCHED_PATHS` contract. The Hook Files Map gains all three shared libraries under `scripts/hooks/lib/`
- **`CLAUDE.md` — new "Canonical Rule Homes" section** listing each cross-cutting rule, the single skill that owns it, and what agents must do instead of restating it
- **`CLAUDE.md` Code Reviewer roles** — said `code-reviewer` delegates to the test specialists; it routes to `backend-reviewer` / `frontend-reviewer` via `skills/shared/review-router/SKILL.md`
- **`CLAUDE.md` Orphan Skill Self-Check Rule** — the `AUTO-FIXED` line no longer describes deletion, and the two distinct `ACTION REQUIRED` classes are documented separately
- **README command tables** — `/devteam:health-check`, `/devteam:adr`, `/devteam:update`, `/devteam:symlinks` and `/devteam:setup` were missing; both READMEs now document all 25. The `/devteam:plan` row was corrected to reflect `product-analyst` as protagonist. The `current-context` exception list was corrected against `grep -L`: it wrongly listed `symlinks` and omitted `health-check`
- **`CLAUDE-md/user-data.md`** — added the `opencode/` strip rule and the four update-check / archive state files under `user-data/`
- **`CLAUDE-md/notifications.md`** — sub-script table reconciled with the real `scripts/hooks/stop/` contents; the tip section now describes the locale data files rather than inline strings
- **`docs/providers.md`** — documents the skill `name` == directory invariant as a cross-provider requirement, corrects the CI job name (`provider-contracts`, not `provider-matrix`), and corrects the packaging note: `strip-tarball.sh` keeps the render engine and provider installers in a Claude install so providers can be added offline, and removes only `opencode/`, `helpers/`, `.claude/`, `.github/`, `.gitignore` and `scripts/install.sh`

### Changed — slim Claude install + on-demand provider bootstrapping
- **Slim Claude installer** — `scripts/install.sh` no longer bundles the cross-CLI plumbing into the client's `.dev-team-agents/`. The following files are stripped from the extracted tarball before install: `scripts/install-opencode.sh`, `scripts/install-codex.sh`, `scripts/render-provider.sh`, `scripts/lib/render_provider.py`, `scripts/lib/{tiers,tool-map,command-map,commands}.json`, and the `opencode/` directory. The default Claude-only client footprint drops by the size of those ~7 files. Users who want opencode or Codex CLI support bootstrap it on demand (see below)
  > **Superseded before release.** `scripts/lib/strip-tarball.sh` now removes only `opencode/` from that list — the render engine, `scripts/lib/*.json` and both provider installers are kept in a Claude install so providers can be added offline. `install-provider.sh` remains the curl-pipe entry point for users starting from scratch.
- **New `scripts/lib/strip-tarball.sh`** — single source of truth for the slim strip rules. Sourced by `install.sh` (during tarball install) and by `.github/scripts/ci/slim-bootstrap.sh` (CI contract test), eliminating duplication. Add or remove a strip entry in one place; CI catches the regression automatically

### Added — multi-provider CI contract net
- **Per-provider contract tests** — new job `provider-contracts` in `.github/workflows/ci.yml` runs across `claude | opencode | codex` with five sequential checks per provider: render → attendance (counts derived from canonical source, never hardcoded) → schema/cross-ref contract → fixture install → fixture validation. The contract checker (`.github/scripts/ci/provider/_contract.py`) enforces: every tier has a column for every provider; every command in `commands.json` has a valid `agent` ref pointing at an existing source agent; opencode agents have frontmatter matching the schema (`mode ∈ {subagent, primary, all}`, `model` carries a provider prefix, `permission` keys are from the allowed set); opencode command snippet entries have all four required keys (`description`, `agent`, `model`, `template`); codex agent TOML parses and carries `name/description/model/developer_instructions` without provider prefix on model and valid `model_reasoning_effort` if present; codex prompts carry a `<!-- description: ... -->` header and follow the `devteam-<name>.md` naming. Violations exit non-zero with a one-line diagnostic
- **`slim-bootstrap` CI job** — new dedicated job verifies (1) a `git archive HEAD | tar -x` extraction + `apply_strip` produces the slim Claude shape (cross-CLI plumbing absent, Claude runtime essentials present — both lists asserted), (2) `install-provider.sh opencode --source` bootstraps `.opencode/` correctly into a slim-claude fixture (22 commands merged into `opencode.json`, plugin copied, skills symlinked, 17 agents), (3) `install-provider.sh codex --source` does the same for `.codex/` (17 agents + 22 prompts + 4 managed hooks + skills)
- **CI scripts externalized** — `.github/workflows/ci.yml` now invokes helper scripts under `.github/scripts/ci/` instead of inlining logic. New layout: `.github/scripts/ci/01-lint.sh`, `02-readme-sync.sh`, `slim-bootstrap.sh`, and `provider/{10-render,20-attendance,30-contract,40-install-fixture,50-validate-installed}.sh` + `_contract.py`. Pipeline is 3 jobs (`lint`, `provider-contracts` ×3, `slim-bootstrap`) with each step a single `bash .github/scripts/ci/...` invocation
- **Negative-test rehearsal** — the contract checker has been locally verified to catch: missing tier column for a provider, dangling `agent` ref in `commands.json`, malformed rendered opencode frontmatter (unknown `permission` key, missing `mode`, etc.). Each prints one diagnostic line and fails the build
- **New `scripts/install-provider.sh`** — curl-pipeable bootstrap that downloads a tarball of the requested version (`main` by default, or `--version vX.Y.Z`) and runs `install-opencode.sh` / `install-codex.sh` from a temp source dir with `--source`. It accepts `--source <path>` for working from a local clone without network. Usage: `bash <(curl -sSL .../install-provider.sh) opencode` or `... codex`
- **install-opencode.sh / install-codex.sh** — added a defensive check that exits with a clear error and bootstrap guidance when invoked from a source dir that lacks the render engine (`scripts/render-provider.sh` or `lib/{render_provider.py,tiers.json,…}` not present). This case happens when a slim Claude install is mistakenly used as the source; the message points the user at the `install-provider.sh` curl-pipe
- **README.md and README.pt-BR.md** — new "How It Works — Single Source, Multi-CLI" section right after "What This Is" with a textual architecture diagram showing the canonical source → render engine → per-provider output flow, and the slim Claude install alongside it. The "Other providers" section is rewritten to use the new `install-provider.sh` curl-pipe as the entry point (instead of pointing at `install-opencode.sh` / `install-codex.sh` inside the framework install, which no longer ships by default)
- **docs/providers.md** — added a note at the end of the "Adding a new provider" section explaining why the install scripts are stripped from slim installs and how `install-provider.sh` bootstraps them on demand

### Removed
- **`workflows/` directory and concept** — the 5 scope-specific workflow files (`design.md`, `fullstack.md`, `mobile.md`, `refactor.md`, `review.md`) and the 5 `/devteam:workflow-*` loader commands are gone. Each scope is now reached directly through its `/devteam:<scope>` command (`/devteam:design`, `/devteam:fullstack`, `/devteam:mobile`, `/devteam:refactor`, `/devteam:review`), which already delegated to the right agent. The `skills/shared/workflow-detection/SKILL.md` skill was removed. `agents/software-architect.md` and `commands/architect.md` no longer reference a separate workflow file. `helpers/orphan-skill-scan.sh` and `helpers/orphan-template-scan.sh` no longer scan a `workflows/` directory. `scripts/install.sh` `KEEP_ROOT` no longer distributes a `workflows/` directory. The 5 `workflow-*` entries were removed from `scripts/lib/commands.json`. CLAUDE.md, both READMEs, `docs/providers.md`, `CONTRIBUTING.md`, and `.github` templates were updated to drop framework-workflow references (`.github/workflows/` and `skills/shared/git-workflow/` are unrelated and kept)

### Added — multi-provider port (single source of truth)
- **Provider-agnostic render engine** — `scripts/render-provider.sh` (+ python engine `scripts/lib/render_provider.py`) renders the canonical `agents/` + `commands/` into the frontmatter shape expected by Claude Code, opencode, or Codex CLI. Agent bodies stay unchanged; a short "Tool conventions" preamble per provider explains how Claude Code tool names map to that provider's native tools. Fails fast on any unknown tier or missing `tier:` key
- **Per-agent `tier:` frontmatter key** — every `agents/*.md` now declares one of `reasoning | backend-exec | frontend | repetitive`. `helpers/agent-lint.sh` validates this key
- **Canonical tier → provider model id map** — `scripts/lib/tiers.json` carries the full model id per tier per provider (`claude`, `opencode`, `codex`). Adding a new provider is one new column, no edits to any agent or skill
- **Per-provider metadata** — `scripts/lib/tool-map.json` (Claude tool names → provider equivalents, used to generate the body's "Tool conventions" preamble) and `scripts/lib/command-map.json` (per-provider output form for slash commands)
- **Per-command metadata** — `scripts/lib/commands.json` declares each `commands/<name>.md`'s tier + lead agent + description, removing any need to add frontmatter to source command bodies
- **`scripts/install-opencode.sh`** — installs dev-team-agents into a project's `.opencode/` (renders 17 agents with opencode-shaped frontmatter, symlinks `skills/`, copies the plugin at `opencode/plugin/dev-team-agents.ts`, deep-merges 27 `devteam:<name>` command keys into `.opencode/opencode.json`)
- **`scripts/install-codex.sh`** — installs dev-team-agents into a project's `.codex/` (renders 17 agents as `.codex/agents/<name>.toml`, renders 27 prompts as `.codex/prompts/devteam-<name>.md` → `/prompts:devteam-<name>`, symlinks `skills/`, writes 4 managed hooks to `.codex/hooks.json` wiring `SessionStart | PreToolUse | PreCompact | Stop` to the existing bash dispatchers)
- **opencode plugin** — `opencode/plugin/dev-team-agents.ts` binds opencode's `event`, `tool.execute.before`, and `experimental.session.compacting` hooks to the same `scripts/hooks/*.sh` that Claude Code uses. Hook behavior stays single-source; only the binding event adapts
- **CI matrix job** — `.github/workflows/ci.yml` runs `provider-matrix` across `claude | opencode | codex`, asserting each emits 17 agents + 27 commands and installs cleanly into a fixture project
- **`docs/providers.md`** — canonical reference for the provider port: tier map, install commands per provider, the `/devteam:plan` UX across providers, how to add a new provider (single column in `tiers.json` + a row in `tool-map.json` + a row in `command-map.json` + one install-$provider.sh shell)
- **README updates** — new "Other providers (opencode, Codex)" section in both `README.md` and `README.pt-BR.md`; CLAUDE.md gains a "Multi-provider port" reference section

### Changed
- **Per-agent model id is now derived from `tier:` + `tiers.json`** — `model:` in `agents/*.md` is kept as the Claude fallback; non-Claude installations ignore it and resolve model via `tiers.json[tier][provider]`
- **Codex slash-command divergence** — Codex CLI's custom-prompt namespace is hardcoded as `/prompts:<name>`, so dev-team-agents commands are exposed as `/prompts:devteam-<name>` in Codex (e.g., `/prompts:devteam-plan`). Claude Code and opencode both preserve the canonical `/devteam:<name>` UX. The divergence is documented in `docs/providers.md`

### Fixed — silent bugs detected by post-SHIP audit
- **codex hooks.json shape (CRITICAL).** The `.codex/hooks.json` file previously emitted an array under `"hooks"` (e.g. `{"hooks": [{"event": "Stop", ...}]}`) but the Codex spec requires an object keyed by event name (`{"hooks": {"Stop": [...]}}`). Each hook `command` field was emitted as an array (`["bash", "../a.sh"]`) but the spec requires a string (`"bash ../a.sh"`). Both bugs caused all 4 lifecycle dispatchers to be silently ignored by Codex. Fixed.
- **`ensure-claude-framework.sh` — hook scripts not materialised in opencode/codex-only setups (CRITICAL).** Both `install-opencode.sh` and `install-codex.sh` now source `scripts/lib/ensure-claude-framework.sh` which copies the Claude-runtime subset (`scripts/hooks/`, `scripts/lib/`, `scripts/helpers/`, `agents/`, `commands/`, `skills/`, `templates/`) to `.dev-team-agents/` in the target project. This is done IDEMPOTentently (only if the hooks dir is absent). Without this, the opencode plugin's `${directory}/.dev-team-agents/scripts/hooks/...` paths and codex hooks.json's `.dev-team-agents/scripts/hooks/...` commands would reference non-existent files, making all lifecycle hooks silently non-functional. Previous codex installer created a dangling symlink to the bootstrap temp dir (deleted after curl-pipe cleanup). Fixed.
- **opencode agent `task` permission always set.** Every opencode agent now gets `permission: { task: "allow" }` unconditionally, regardless of whether the source agent's Claude `tools:` line listed `Task`. Per the framework's design, any agent may delegate via subagent. Without this, reviewers and other read-only agents would be prompted before each `task` call.
- **opencode `options.effort` removed (no-op).** The `options.effort: high|default|low` field previously emitted in every opencode agent's frontmatter is removed. Opencode's schema has no `effort` field — unknown frontmatter is silently routed into an untyped `options` object with zero effect. Documented in `docs/providers.md` Known Limitations.
- **Renderer preamble extended (skill-loading + subagent-spawn idioms).** The per-provider "Tool conventions" block that opens every rendered agent body now covers two new idiom classes: (a) how to interpret `Load skills/<category>/<name>/SKILL.md` (opencode → `skill({ name: '<name>' })`, codex → `Read .dev-team-agents/skills/<category>/<name>/SKILL.md`), and (b) how to interpret `spawn the agent at .claude/agents/dev-team/<X>.md` (opencode → `task({ name: '<X>' })`, codex → `spawn_agent({ agent_type: '<X>' })`). Source in `scripts/lib/tool-map.json`.
- **Contract tests tightened.** New shared contract validators: `check_tool_map_idiom_notes` (each non-claude provider's tool-map entry must carry `idiom_notes` — catches forgotten preamble additions when adding a provider column), `check_slug_uniqueness_in_tool_map` (no duplicate `from` keys), `check_installer_references` (`install-opencode.sh` / `install-codex.sh` must source `ensure-claude-framework.sh`). The codex `check_codex_hooks_json_shape` validator now enforces event-keyed object structure, `command` is string, and each command path resolves on disk. `50-validate-installed.sh` now asserts `.dev-team-agents/scripts/hooks/stop.sh`, `pre-tool-use.sh`, `session-start.sh`, `pre-compact.sh` exist on disk after both opencode and codex installs. `slim-bootstrap.sh` asserts hooks are materialised after both bootstrap steps.
- **`ensure-claude-framework.sh`** — new helper `scripts/lib/ensure-claude-framework.sh` containing the `ensure_claude_framework()` bash function. Sourced by both `install-opencode.sh` and `install-codex.sh`. Copies the runtime subset to `.dev-team-agents/` idempotentently, so that hook scripts are always project-local and survive bootstrap temp-dir cleanup.
- **Per-provider install docs.** New `docs/install-claude.md`, `docs/install-opencode.md`, `docs/install-codex.md` — each a focused step-by-step reference with troubleshooting. README "How to Install" collapsed to a table of one-line curl commands pointing at each doc.
- **`docs/providers.md` Known Limitations section.** Covers opencode effort no-op, per-provider skill-loading idiom differences, and codex UX divergence.

## [1.11.0] - 2026-07-24

### Added
- **Push & GitHub Actions monitoring** — new `skills/shared/github-actions/SKILL.md`. When the user explicitly asks to push and `gh` is configured, agents watch the triggered Actions run and, on failure, run a capped diagnose→fix→re-push loop (max 3 attempts) with a one-line summary each cycle. Wired into `/devteam:pr` and a new **Push & CI Monitoring Rule** in `CLAUDE.md`
- **README agent list** — both READMEs (EN/pt-BR) now list all 17 agents grouped by role with a one-line summary each
- **Mandatory post-implementation handoff** — `/devteam:backend`, `/devteam:frontend`, `/devteam:mobile`, and `/devteam:fullstack` now always hand off to `code-reviewer` + `qa-specialist` after implementation, presenting a single consolidated block of critical findings
- **`qa_browser` preference** — `qa-specialist` prefers the in-app Claude browser for browser testing; in the CLI it asks which browser to use (quiz) and can save the choice as the `qa_browser` default in `preferences.json`

### Changed
- **`/devteam:plan` reworked** — `product-analyst` is now the protagonist and produces a **business-only** requirements document ready to become sprints; `software-architect` joins only on explicit technical request. The `product-analyst` agent gained a fixed interrogation methodology (7 lenses), an anti-overengineering rule, and a 3-category finding model
- **Sprints reorganized** — sprint files now live under `docs/backlog/sprints/` as `sprint-<n>.md`, with a `sprints.md` status index (Planned → In progress → Done) kept current as sprints finalize
- **Test creation is now gated** — `/devteam:backend|frontend|mobile|fullstack|fix|refactor` create tests only when the project sets `TESTS_REQUIRED=yes` (absent key defaults to running tests); when `TESTS_REQUIRED=no` the test phase is skipped entirely
- **`/devteam:review` with no arguments** now asks a dynamic quiz — current local branch / another local branch / a PR link (GitHub, GitLab, Bitbucket, …) / other — and acts on the chosen target
- **Sprints designed for parallel execution** — `product-analyst` now decomposes scope for maximum parallelism and fills a **Parallel Execution Plan** (waves of mutually independent tasks). The `backlog-template` sprint file gained per-task `Wave` + `Worktree branch` fields and a waves table. Isolation model is explicit: worktree-per-task always; isolated Docker stack per worktree **only when the project uses Docker** — otherwise parallelism is by worktree alone

### Removed
- **Lifecycle workflow commands** — `/devteam:workflow-new`, `/devteam:workflow-maintenance`, `/devteam:workflow-bugfix`, `/devteam:workflow-inherited`, and `/devteam:workflow-security-patch`, plus their `workflows/*.md` files. These lifecycle concerns are now encapsulated in the agents (`software-architect` built-in behavior + the direct commands). Scope-specific workflows (design, fullstack, mobile, refactor, review) are retained

---

## [1.10.0] — 2026-07-21

### Added
- Worktree preferences in `preferences.json` — four keys (`worktree_active`, `worktree_base_branch`, `worktree_path`, `worktree_docker_isolate`) let coding agents default to a git worktree per task without asking. `scripts/lib/preferences-defaults.json` is the new canonical default schema, read by both `install.sh` and the session-start health check
- Health-check backfill — `session-start.sh` fills any missing `preferences.json` key from the canonical schema on every session (idempotent, preserves existing user values), self-healing installs that predate a newly added key
- Docker isolation per worktree — `skills/shared/worktree/references/docker-isolation.md` describes spinning up an isolated `docker compose -p <project>-wt-<ctx>-<title>` stack (namespaced containers/volumes/networks, host ports not published, teardown scoped to the isolated project only)
- `/devteam:learn` now declares a commit manifest in its plan (Step 3) and auto-commits the knowledge-base updates after execution (conventional commits, local only, no push). New `--no-commit` argument opts out

### Changed
- Worktree decision is now a three-level cascade — `.dev-team-agents/.worktree-session` (per-session override) → `worktree_active` in `preferences.json` (default) → ask once (legacy installs). Propagated to the 8 coding agents, `software-architect` worktree detection, and `CLAUDE.md`
- Worktree base branch is auto-detected (`origin/HEAD` → current branch) instead of assuming `beta` or `master`; `worktree_path` makes the worktree location configurable (default `.dev-team-agents/worktrees`)
- Worktree finalization enforces rebase-onto-base → resolve → merge → teardown of the worktree and its isolated Docker stack only, never the main infrastructure
- The coding agents' worktree prompt now uses `AskUserQuestion` (quiz-first) instead of a plain `(yes / no)` text prompt
- Synced the preferences schema across the `user-preferences` skill, `setup-assistant`, installation guides (EN/pt-BR), and both READMEs

---

## [1.9.3] — 2026-07-19

### Fixed
- `/devteam:update` now repairs a broken installation instead of falsely reporting "Up to date". When `.dev-team-agents/user-data/.installed-version` is missing or empty (`Installed: unknown`), the version check exited silently and the command reported the install as current; it now force-reinstalls the latest release to rewrite the metadata and clears the cached ETag so a stale `304` cannot mask the mismatch
- `01-check-updates.sh` no longer treats an install that is behind the still-latest release as up to date. A `304 Not Modified` short-circuited before comparing the local version against the latest release, silencing the "update available" notification after its first fire. The resolved version is now cached alongside the ETag (`.last-releases-version`) and reused on `304` to complete the comparison

---

## [1.9.2] — 2026-07-17

### Added
- `/devteam:symlinks` command — detects the OS, runs `fix-symlinks.sh` to repair materialized `.claude/` links, and walks the user through the OS fix (quiz-first) when native symlinks are blocked

---

## [1.9.1] — 2026-07-17

### Fixed
- `scripts/fix-symlinks.sh` now removes the legacy `stop/02-graphify-refresh.sh` sub-script during an in-place repair. On stale Windows installs the old sub-script called a `graphify-refresh.sh` that exited non-zero when graphify was absent, looping the Stop hook; a full update already drops it via the install-dir replace, but a symlink-only repair did not

---

## [1.9.0] — 2026-07-16

### Added
- `scripts/fix-symlinks.sh` — repairs `.claude/` links materialized as plain files instead of symlinks (Windows without Developer Mode / `core.symlinks`); auto-fixes when the OS allows and otherwise prints three remediation options. Detected automatically at session start (`[DEVTEAM:SYMLINK_BROKEN]`) and verified at install time; health-check Category 1 now distinguishes OK / MATERIALIZED / MISSING

### Changed
- Documented the Windows materialized-symlink repair flow across README (EN/pt-BR) and the installation guide

---

## [1.8.2] — 2026-06-29

### Fixed
- `graphify-refresh.sh` exits `0` on skip instead of non-zero, preventing a Stop-hook loop when graphify is not installed

---

## [1.8.1] — 2026-06-28

### Fixed
- Removed an unused `_notify` function in `session-start.sh`

---

## [1.8.0] — 2026-06-28

### Added
- `/devteam:learn` command for consolidating session decisions, patterns, and discoveries into docs, wiki, and ADRs
- Post-execution review step in `software-architect` and auto-learn hand-off in `/devteam:commit`

---

## [1.7.4] — 2026-06-28

### Fixed
- Suppress WSL `BASH_ENV` bashrc noise on hook invocation (follow-up to 1.7.3)

---

## [1.7.3] — 2026-06-24

### Fixed
- Suppress WSL `BASH_ENV` bashrc noise on hook invocation

---

## [1.7.2] — 2026-06-24

### Fixed
- Enforce LF line endings in the target project `.gitattributes` on install

---

## [1.7.1] — 2026-06-24

### Added
- First-time setup guard with quiz in `project-context`
- `SessionStart` emits a structured signal when `preferences.json` is missing
- Installer injects a pre-compact auto-summary rule into the project `CLAUDE.md`; health-check detects and auto-fixes it when missing

### Changed
- Added `.gitattributes` to enforce LF line endings in the repository

---

## [1.7.0] — 2026-05-18

### Added
- Anonymous usage telemetry via PostHog, wired into `install.sh` and `update.sh`; `PRIVACY.md` documents what is collected and how to opt out

---

## [1.6.7] — 2026-05-18

### Fixed
- Prune stale skill symlinks during update
- Resolve shellcheck warnings in hook and lint scripts

---

## [1.6.6] — 2026-05-18

### Fixed
- Anchor the fingerprint uniqueness check to registration lines only

---

## [1.6.5] — 2026-05-18

Large refactor/performance release focused on reducing per-session and per-spawn context-budget usage.

### Added
- `stack-detection` skill wired to agents; iOS and Android platform skills
- `interaction-patterns` skill (quiz-first rule) and `push-notifications` skill
- `validate-commit-msg.sh` gate in `/devteam:commit`; `workflow-mobile` and `workflow-design` shortcut commands
- Fingerprint uniqueness check, orphan-template scanner, and additional CI scans

### Changed
- Fragmented `CLAUDE.md` into `CLAUDE-md/` sub-files; extracted large inline sections across agents and skills (project-context, mobile, integrations, frontend, ui-ux) to `references/` subdirectories
- Moved dev-only tools to `helpers/`; moved the context-cache path to `user-data/`; canonicalized tools order; added the Hook Files Map
- Made agents stack-agnostic — removed Docker-first and stack-prescriptive language

### Fixed
- Restored the worktree session-file gate across coding agents; hardened `rollback.sh` and `pre-compact.sh` guards; corrected the CI fast-path comparison and fingerprint regex

---

## [1.6.4] — 2026-05-13

### Fixed
- README sync check compares section counts instead of header text

---

## [1.6.3] — 2026-05-13

### Added
- `release-prep` skill; ADR, backlog-item, and runbook templates
- Context cache, discovery lockfile, and graphify skip conditions; PreCompact hook and rollback script
- `conventional-commits` `validate.sh`; size-limits check; mobile and design workflows

### Changed
- Reduced file sizes across architect, database, setup, and reviewer agents; extracted large devops and docs skills to `references/`
- Extended orphan-skill-scan to cover `commands/` and `workflows/`; added Portuguese translations for agents and installation guides

### Fixed
- Implemented the worktree session-file gate in all coding agents; removed non-canonical frontmatter keys from design skills

---

## [1.6.2] — 2026-05-12

### Changed
- Restructured README for first-time readability; extracted the agent reference and installation guide to `docs/`

---

## [1.6.1] — 2026-05-12

### Added
- `/devteam:mobile` and `/devteam:adr` commands
- Plan-gate enforcement across all implementation commands; context estimation via transcript tokens with a preferences fallback

### Changed
- Reduced the git-log window from `-20` to `-10` across 10 agents; expanded the preferences schema (`transcript_multiplier`, `model_max_tokens`)

### Fixed
- Disabled Claude co-authoring in git artifacts and added a Jira REST API fallback; reclassified plans as conversation items using the user's preferred language; added a daily gate to the notifier tip-of-session; fixed the graphify-setup skill path in `setup-assistant`

---

## [1.6.0] — 2026-05-11

### Added
- `mobile-developer` agent with React Native, Expo, and Flutter skills
- Material Design 3 and iOS HIG mobile design skills

---

## [1.5.5] — 2026-05-11

### Fixed
- `check-updates.sh` no longer exits with code 1 when the GitHub API returns an empty response

---

## [1.5.4] — 2026-05-11

### Fixed
- Exclude repo-only files from the distributed package
- Remove the rollback feature and `.previous` directory from the installer

---

## [1.5.3] — 2026-05-11

### Changed
- Trimmed all skill descriptions to reduce context-budget usage

---

## [1.5.2] — 2026-05-11

### Fixed
- Jira MCP setup checks deferred tools via ToolSearch before showing setup instructions

---

## [1.5.1] — 2026-05-11

### Fixed
- Skip the Graphify prompt when already configured; strip `agent-lint.sh` from the distributed package

---

## [1.5.0] — 2026-05-11

### Added
- User preferences system (`preferences.json`) with a language prompt on install; notification system and the `04-notifier.sh` stop sub-script
- `user-preferences` and `notifier` shared skills; per-engine database skills for all 7 engines
- Architecture skills (event-driven, rate-limiting, api-versioning); `diataxis-framework`; fullstack workflow; recovery paths in all workflows
- Community health files and GitHub templates; rollback support in the installer/update script; session-start staleness hook

### Changed
- Migrated command context detection to the `current-context` skill and `spawn-classifier`; rewrote `/devteam:refactor` with test-first coverage and dependency mapping; expanded database-specialist engine detection
- Untracked `session-summary.md` and added it to `.gitignore`

### Fixed
- Removed the manual shellcheck `apt-get install` step in CI

---

## [1.4.0] — 2026-05-10

### Added
- MIT `LICENSE` file
- `.github/workflows/ci.yml` — frontmatter validation, orphan scan, shellcheck, README sync check
- `scripts/agent-lint.sh` — validates frontmatter on all `agents/*.md`
- Stop hook sub-scripts: `02-orphan-skill-scan.sh`, `03-agent-lint.sh`
- Orphan skill scan Phase 3: duplicate skill detection

### Changed
- `.claude/settings.json` uses the stop dispatcher (`scripts/hooks/stop.sh`) instead of direct orphan scan
- Fixed 23 real duplicate skill references across 6 agents

---

## [1.3.16] — 2026-05

### Added
- `/devteam:update` command for checking and applying updates
- 13 new skills across security, testing, database, devops, and integrations
- 7 new architecture skills; updated `api-design`
- 7 new shared skills; refactored `comments-policy` (417 → 76 lines)
- `workflows/refactor.md` and `workflows/review.md`
- Jira integration section in 7 agents; `skills/integrations/jira/SKILL.md`

### Changed
- Refactored 4 agents by extracting skills: `db-comparison`, `setup-health-check`, `frontend-patterns`, `ssh-remote-access`
- `/devteam:*` commands namespaced (were `/devteam-*`)
- `session-summary.md` moved to `user-data/` directory

---

## [1.3.0] — 2026-05

### Added
- Comprehensive `/devteam:*` slash commands (plan, backend, frontend, fullstack, fix, refactor, architect, review, qa, security, dba, devops, tester, docs, pr, design, commit, update)
- Graphify integration for visual codebase navigation
- Wiki knowledge base system (`docs/wiki/`)
- Contradiction Guard in `project-context` skill

### Changed
- Agents enforce human-only authorship in git artifacts (no Claude attribution)
- `setup-assistant` adds audit step, devops/tests doc dirs

---

## [1.2.0] — 2026-04

### Added
- `skills/shared/` modular skill system
- `agent-creator` and `skill-creator` skills
- Release preparation skill (`release-prep`)
- `session-summary.md` per-session notes (multi-agent append pattern)

### Changed
- Skills extracted from agents to reduce inline duplication
- Auto-routing skill for agent delegation

---

## [1.1.0] — 2026-04

### Added
- Core agent roster: `backend-developer`, `frontend-developer`, `database-specialist`, `devops-specialist`, `qa-specialist`, `security-specialist`, `software-architect`, `product-analyst`, `technical-writer`, `code-reviewer`, `setup-assistant`
- Worktree isolation pattern for coding agents
- `skills/shared/project-context/SKILL.md` — foundational context loader
- `skills/shared/conventional-commits/SKILL.md`
- Pre-tool-use update check hook (`01-check-updates.sh`)
- Stop hook for session summary (`01-session-summary.sh`)
- Orphan skill scan (`scripts/orphan-skill-scan.sh`)

---

## [1.0.0] — 2026-03

### Added
- Initial release: installer (`scripts/install.sh`), updater (`scripts/update.sh`)
- 5 core workflows: `new-project`, `bug-fix`, `maintenance`, `inherited-project`, `security-patch`
- `templates/plan-template.md`
- `CLAUDE.md` authoring standards

[Unreleased]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.57.0...HEAD
[2.57.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.56.0...v2.57.0
[2.56.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.55.2...v2.56.0
[2.55.2]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.55.1...v2.55.2
[2.55.1]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.55.0...v2.55.1
[2.55.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.54.0...v2.55.0
[2.54.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.53.0...v2.54.0
[2.53.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.52.0...v2.53.0
[2.52.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.51.0...v2.52.0
[2.51.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.50.3...v2.51.0
[2.50.3]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.50.2...v2.50.3
[2.50.2]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.50.1...v2.50.2
[2.50.1]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.50.0...v2.50.1
[2.50.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.49.1...v2.50.0
[2.49.1]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.49.0...v2.49.1
[2.49.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v2.48.0...v2.49.0
[1.9.3]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.9.2...v1.9.3
[1.9.2]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.9.1...v1.9.2
[1.9.1]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.9.0...v1.9.1
[1.9.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.8.2...v1.9.0
[1.8.2]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.8.1...v1.8.2
[1.8.1]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.8.0...v1.8.1
[1.8.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.7.4...v1.8.0
[1.7.4]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.7.3...v1.7.4
[1.7.3]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.7.2...v1.7.3
[1.7.2]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.7.1...v1.7.2
[1.7.1]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.7.0...v1.7.1
[1.7.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.6.7...v1.7.0
[1.6.7]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.6.6...v1.6.7
[1.6.6]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.6.5...v1.6.6
[1.6.5]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.6.4...v1.6.5
[1.6.4]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.6.3...v1.6.4
[1.6.3]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.6.2...v1.6.3
[1.6.2]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.6.1...v1.6.2
[1.6.1]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.6.0...v1.6.1
[1.6.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.5.5...v1.6.0
[1.5.5]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.5.4...v1.5.5
[1.5.4]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.5.3...v1.5.4
[1.5.3]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.5.2...v1.5.3
[1.5.2]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.5.1...v1.5.2
[1.5.1]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.5.0...v1.5.1
[1.5.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.3.16...v1.4.0
[1.3.16]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.3.0...v1.3.16
[1.3.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/Dev-Toolbelt/dev-team-agents/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Dev-Toolbelt/dev-team-agents/releases/tag/v1.0.0
