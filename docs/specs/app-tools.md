---
status: approved
touches: [backend, frontend]
depends_on: []
ai: false
---

## Spec — App Tools menu: logo kit, SEO guide and design system on their own

### User Story
As an agency user of the desktop app, I want to run the logo kit, the SEO guide or the design system on its own, either to get the files and download them or into a project I already have, without creating a new site project, so that a client who needs only one of these gets it in minutes.

### Context
The three activities exist today only as steps of the Static site workflow. This spec offers each one alone from a **Tools** button left of **New project**, reusing the workflow screens. A tool runs in one of two destinations: **No project** (the default), where devteam makes a run folder on this machine and the user downloads or saves the results, or **Dev Team Agents project**, where the results land in a project already bound on this machine, in the same places a Static site run would put them. Decision record: ADR-0092. Interface: `docs/specs/app-tools-contract.md`.

### Links
- **PRD rules**: none — no PRD
- **Contract**: `docs/specs/app-tools-contract.md`
- **Flow**: none — the screens reuse the New project flow's intake and run screens
- **Decision record (pre-run check)**: ADR-0120 (`docs/development/adrs/0120-tools-ask-their-questions-before-the-run-a-read-only-pre-run-check.md`)

### Acceptance Criteria

**Scenario S1: Tools button and its items**
- Given the Projects screen with a CLI that offers the three tools
- When the user opens the **Tools** button, placed immediately left of **New project**
- Then it lists **Logo Kit**, **SEO guide** and **Design system**, each with its own icon, and no tool appears in the **New project** menu

**Scenario S2: Tools button when no tool is available**
- Given the tool list is loading, failed to load, or is empty (an older CLI)
- When the user hovers or focuses the **Tools** button
- Then the button does nothing and says why, the way **New project** does in the same states

**Scenario S3: Choosing where the results go**
- Given the user picked a tool
- When the tool screen opens
- Then the client files come first, with no step numbers, then the privacy note, then one folded section, **More settings**, holding the destination, the AI tool and the tool's options, none of them numbered; the folded trigger summarizes the choices (**No project** or the project's name, and the AI tool's name), and the section opens by itself when one of its parts blocks Start (no AI tool found, **Dev Team Agents project** with no project, a failed check). The destination offers **No project, just download**, selected by default, and **Dev Team Agents project**; choosing **Dev Team Agents project** asks for one of the projects this app has bound, picked from a searchable list of their names alone in alphabetical order (the project selected in the Projects list, if any, comes preselected) or a folder the user chooses, and a folder that is not a bound project is refused with how to bind it

**Scenario S4: Choosing the AI tool**
- Given a destination is chosen
- When the user picks the AI tool that runs the activity
- Then a tool that cannot run unattended or is not signed in is shown as a problem with its fix, and Start stays disabled; with **Dev Team Agents project**, a tool not set up in that project is shown the same way

**Scenario S5: Client files per tool**
- Given the tool screen
- When the user adds the client files
- Then Logo Kit asks for one or more logo references (image, PDF or vector), SEO guide asks for the client's briefing files, and Design system asks for one brand image; Start stays disabled until the minimum is met

**Scenario S6: Running and following progress**
- Given every check passes
- When the user presses Start (after the pre-run check of S22 has cleared, or does not apply to the tool)
- Then the run screen shows each step's state, elapsed time and activity as the Static site run does, and the user may stop it or minimize it with **Minimize** (it has no **Back** link); a minimized run keeps running and is followed from the run surfaces of `app-run-center` (S1–S9)

**Scenario S7: Results in a project**
- Given a tool run with **Dev Team Agents project** finished
- When the user opens its step
- Then the files it produced are shown with the same preview, copy, reveal, open and save actions as the Static site run, they are in the same locations a Static site run would put them in that project, and the run's end lists them as written and not committed

**Scenario S8: The project's site run is untouched**
- Given a project that holds a Static site run, finished or stopped
- When a tool runs with **Dev Team Agents project** there
- Then the Static site run can still be resumed, and its results are still shown, as before the tool ran

**Scenario S9: One run at a time per project, the next one queued**
- Given a workflow or a tool is running in a project, or waiting there on an approval
- When the user starts a tool with **Dev Team Agents project** on the same project and every other check passes
- Then the run is not refused: the intake says the project is busy and offers **Add to queue** instead of Start, and the queued run starts on its own when the project is free, as `app-run-center` S16–S26 define; the two runs never run in the project at the same time

**Scenario S10: A second run of the same tool in a project**
- Given the project already has the output of that tool
- When the tool runs again with **Dev Team Agents project** there
- Then the earlier output is kept as a numbered earlier version and the new one takes its place; nothing is deleted

**Scenario S11: The SEO guide needs a briefing**
- Given the SEO guide tool, in either destination
- When it runs with the client's briefing files
- Then it first writes the client briefing and then the SEO guide, and both are shown as results

**Scenario S12: Every supported AI tool**
- Given each AI tool the app supports for workflows
- When it is chosen for any of the three tools, in either destination
- Then the run behaves as in S6 and S7 (or S15), or the checks of S4 say why it cannot

**Scenario S13: Interface language**
- Given the app language is Portuguese
- When the user opens the Tools button, a tool screen, and the results of a run with no project
- Then every new text is in Portuguese

**Scenario S14: Running with no project**
- Given **No project, just download** is chosen and every check passes
- When the user presses Start
- Then the run starts without the user choosing any folder, in a new folder devteam creates on this machine for that run alone, the AI tool is prepared there by devteam, no git repository is created and nothing is committed, and progress shows as in S6

**Scenario S15: Results of a run with no project**
- Given a run with no project finished
- When the run screen shows its end
- Then it lists the files the run generated, each step's results can be previewed as in S7, and the screen offers **Download .zip** and **Reveal**; it offers no save-to-folder

**Scenario S16: Download .zip**
- Given the results of a run with no project
- When the user chooses **Download .zip** and confirms the save dialog, which opens in the Downloads folder with a name made of the tool and the run
- Then the zip holds exactly the listed files, under their paths in the run folder, and neither the client's files nor the AI tool's setup files

**Scenario S17: Save to folder (CLI only)**
- Given the results of a run with no project, and a CLI user running `devteam workflow export --written --to-dir <folder>`
- When the folder is an existing one
- Then the app offers no save-to-folder; the CLI creates a new folder named after the run inside it, holding exactly the listed files; when a folder of that name already exists, nothing is written and the user is told so; a folder inside devteam's own data is refused

**Scenario S18: A run with no project is not a project**
- Given one or more runs with no project, finished or not
- When the user looks at the Projects list, the **Dev Team Agents project** picker, or the projects devteam lists on this machine
- Then none of the run folders appears in any of them, and no project's bind, settings or run history changes

**Scenario S19: Two runs with no project at once**
- Given a run with no project is in progress
- When the user starts another tool, or the same tool again, with no project
- Then the second run starts in its own new folder and both runs proceed

**Scenario S20: A failed run with no project**
- Given a run with no project stopped or failed at a step
- When the user chooses **Run again** on its run screen
- Then the tool's intake opens, and starting it makes a new run in a new folder; the earlier folder and what its finished steps wrote stay (S21)

**Scenario S21: The run folder is kept**
- Given a run with no project ended, in any state
- When the app is closed, devteam is updated, or another run starts
- Then the run folder and its files stay where they are until the user deletes them; the app offers **Reveal** and no delete action

**Scenario S22: The check on Start**
- Given a tool with a pre-run check (S31–S33), every intake check passing, and its client files added
- When the user presses **Start** (or **Add to queue**, S9)
- Then the app first shows that the tool is checking for questions, with **Cancel** offered; the check reads the client files and asks what the tool would otherwise stop on; when it returns no questions the run starts as in S6 with no pause; when it returns questions they are shown as in S23
- And the check writes nothing in a project, under either destination; it takes no project run lock, creates no run folder and is not listed as a run in `app-run-center`
- And a run that is started can still stop and wait for the user as it does today, on an Open Decisions block or an approval; the app does not answer that from the intake (S24–S27 cover the check only)
- And a check that fails offers **Download log** (S26)

**Scenario S23: Numbered questions**
- Given the check returned questions
- When the intake shows them
- Then they appear under **Tool questions** as a numbered list, one question per number, in the wording the tool gave; each question has one text field labelled with its number and its text, and at most 1000 characters are accepted with a visible counter
- And a question that has a recommendation shows **Use the recommendation**; pressing it fills the field with the recommendation, which the user may still edit
- And a question left empty (or holding only spaces and line breaks) is never asked again: with a recommendation it takes that recommendation; with none it has no answer, and the command uses its unattended default or stops as today
- And focus moves to the first field, and the intake shows which check it is, out of three

**Scenario S24: Check again**
- Given the user has answered one or more questions
- When the user presses **Check again**
- Then the tool checks again with the earlier questions and answers; it asks only what is still open or what an answer raised; the new questions replace the list and are numbered anew
- And when the re-check returns no questions the run starts as in S6, with the answers used

**Scenario S25: Cap reached**
- Given three checks have run and the third still returns questions, or the user has reached the third check
- When the intake shows the open questions
- Then **Check again** is no longer offered; **Run anyway** and **Cancel** are offered
- And **Run anyway** starts the run; each open question with a recommendation takes that recommendation, and each open question without one has no answer and the command uses its unattended default or stops as today; the run record marks the outcome as cap-reached, each open question with `answer: null` and `source` set to `recommendation` or `none`
- And **Cancel** returns to the intake with the answers kept and nothing started

**Scenario S26: Provider failure or sign-in**
- Given the AI tool that runs the check fails, is not signed in, or returns questions the app cannot read
- When the check stops
- Then the intake shows the problem in the same place and form as S4, with its fix (the sign-in command where one exists) and **Check again**; the same holds for every kind of failure, an unreadable result included, and **Download log** is offered beside it (ADR-0120 § 10)
- And Start stays disabled until the problem is cleared (**Check again** that succeeds); the intake offers no way to start the run without its check

**Scenario S27: Cancel during a check**
- Given a check is running
- When the user presses **Cancel**
- Then the check stops, its temporary files are removed, nothing is started, and the intake returns to the state it had before the check, with earlier answers kept

**Scenario S28: Changed inputs or AI tool discard the result**
- Given the intake holds questions, answers or a cleared check
- When the user adds, removes or changes a client file, or picks another AI tool
- When the user changes one of the tool's options instead, the same applies
- Then the questions, answers and result are discarded, and the intake says the check is out of date; the next Start runs the check again

**Scenario S29: Run again prefills the earlier answers**
- Given a tool run ended (failed or stopped) and the user chose **Run again** (S20)
- When the tool's intake opens
- Then each question the earlier run recorded with an answer is shown with that answer in its field, and the earlier run's questions with no answer are shown empty
- And Start runs the check again with those answers as the starting point
- And the prefilled questions are not a result of any check, so they are not discarded by S28 while no check has run on them: when the user removes a missing file and adds it again, they stay

**Scenario S30: Run without checking (removed)**
- Removed 2026-12-30 at the user's request: the app offers no way to start a run without its check. A check that keeps failing blocks the tool in the app; **Run anyway** at the cap (S25) is the only way past it
- And a tool whose CLI does not offer the check (an older CLI) shows no check and starts as today

**Scenario S31: Design system questions**
- Given the **Design system** tool with a brand image added
- When the user presses **Start**
- Then the check asks only about: the brand name, when it cannot be read or is ambiguous; colours or typefaces that can only be approximated, asking whether to accept the approximation (recommended: accept) or to give exact values; and anything else the designer would return as an open decision

**Scenario S32: Logo kit questions**
- Given the **Logo Kit** tool with one or more logo references added
- When the user presses **Start**
- Then the check asks only about text in a reference that cannot be read, asking for its transcription as plain text; it asks for no recommendation, so **Use the recommendation** is not shown, and the tool never guesses a letter

**Scenario S33: SEO guide questions**
- Given the **SEO guide** tool with the client's briefing files added
- When the user presses **Start**
- Then the check asks about the briefing first: files that disagree, an ambiguous answer, and a critical question the form leaves unanswered
- And then it asks about the decisions the guide would otherwise leave open: AI-crawler policy, target search engines, the production domain when the briefing has none, and the Facebook app id when the client wants Facebook Insights
- And both groups appear on the same screen, numbered in that order, and their answers reach the run

**Scenario S34: Start only on a ready destination**
- Given a tool's intake with a destination, a check that cleared or none, and any control that starts the run (**Start**, **Check again** when it clears the check, **Run anyway** at the cap, the automatic start after a clear check, **Resume**)
- When the user starts the run
- Then the app asks the tool's preflight right before the start, and before a resume without its inputs; a check that fails refuses the start before any child process is spawned, and the intake shows the check's message and its fix
- And the unbound-folder and no-git messages are shown in the interface language (S13)
- And a run with no project (S14) runs the same preflight in the main process before it starts

**Scenario S35: A folder without git**
- Given a run with no project, or a pre-run check in its throwaway folder, and no `.git` in that folder or in any parent
- When it runs
- Then the run does not fail for that reason: its git steps are skipped, the session is told so (ADR-0073 § 7), and no repository is created
- And a bound project outside a git work tree is refused by the preflight with `reason: no-git` and the fix `git init`; this is by design, because a project's commits need git
- And where a `.git` is present but git cannot read the repository, the engine warns once per step, when the client inputs folder exists, that ignore protection could not be verified, and the step goes on

### Out of Scope
- Other steps of the Static site workflow as tools (social share image, content map, layouts, prototype)
- Committing or pushing what a tool writes, in either destination
- Listing earlier tool runs, in a project or with no project, after the app restarts: owned by `app-run-center` (the Execuções screen and its Histórico), not by this spec
- Deleting a run folder from the app or the CLI
- Running a tool with **Dev Team Agents project** on a folder that is not bound on this machine (the **No project** destination covers a client with no project)

### Dependencies
- **Depends on**: none
- **Blocks**: none

### Amendment Log
- 2026-12-30 | technical-writer | S22: a failed check offers **Download log**; S26: no skip control, **Download log** instead; S30 marked removed (ID kept, older-CLI line kept); S34 readiness gate and S35 folder without git added; S1–S33 otherwise unchanged | user decision: **Run without checking** removed (ADR-0120 § 10 amendment)
- 2026-12-04 | software-architect | drafted from the user's request; S10, S11 and the commit rule follow the recommended options and change if the user chooses otherwise | open decisions pending
- 2026-12-05 | software-architect | the project is optional: S3 offers **No project** (default) and **In a project**; S4, S7–S12 and S13 qualified by destination; S14–S21 added for the run with no project (run folder, results, download, save, not a project, parallel runs, resume, retention) | the user approved the prototype's design change
- 2026-12-05 | software-architect | approved with the implementation; S20 states the two cases where a run with no project cannot be resumed (a devteam update since it stopped, an app restart) | the user approved the prototype with the optional-project design
- 2026-12-05 | frontend-developer | S3 describes the tool intake layout: files first and unnumbered, then the privacy note, then a folded **More settings** (destination, AI tool, options) with a summary and auto-open when a part blocks Start; the destination label is **No project, just download** | user approved the plan and prototype
- 2026-12-05 | frontend-developer | S15 lists only **Download .zip** and **Reveal**; S17 keeps its ID and is CLI only (`devteam workflow export --written --to-dir`, same rules); the app offers no save-to-folder | user request to drop Save to folder from the app
- 2026-12-05 | software-architect | S20 rewritten: the app does not resume a run with no project; **Run again** opens the intake and starts a new run in a new folder (resume stays a CLI-only `--path <run folder> --resume`) | scoped review [SPEC-DRIFT]: the app's run-folder resume could not survive a restart or a core update
- 2026-12-05 | product-analyst | S6: the run screen's **Back** link becomes **Minimize**, and a minimized run is followed from the `app-run-center` run surfaces | approved plan `plan-app-run-center.md` (D3)
- 2026-12-05 | product-analyst | S9 rewritten: a tool started **In a project** on a busy project is queued and starts on its own instead of being refused; Out of Scope's line on listing earlier runs now points at `app-run-center` | approved plan `plan-app-run-center.md` (D4, D5) and ADR-0094
- 2026-12-17 | software-architect | S22–S33 added: tools ask their questions before the run (pre-run check), per ADR-0120; S23 and S25 state that an empty answer takes its recommendation or none, S28 adds options as a key (ADR-0120 decisions 7, 9, 10) | approved plan plan-tool-pre-run-clarification.md (D1–D5, pre-flight sweep)
- 2026-12-17 | software-architect | S6: the When names the pre-run check of S22 as a step before the run starts, where the tool has one; no other change to S1–S21 | ADR-0120 (contradiction check against S22)
- 2026-12-17 | frontend-developer | S26 states the shipped behavior: every failure, an unreadable result included, offers **Check again** in the section and **Run without checking**, not a separate **Try again**; S29 says an unchecked prefill survives re-adding a missing file; S30 says **Run without checking** is disabled while the intake itself is not ready, since the run could not start; S23 counts an answer of only spaces or line breaks as empty | scoped review of the pre-run check (spec drift against the code)
- 2026-12-30 | frontend-developer | the destination **In a project** is now labelled **Dev Team Agents project** (earlier entries keep the old name); S3's project choice is a searchable, alphabetical list of names alone | the user asked for it
- 2026-12-30 | frontend-developer | S1, S6: each tool's intake and each run open in tabs of their own, with no way back inside them (ADR-0124 amendment) | the user asked for it

---
Review the criteria above — tell me if anything needs to change before this becomes a sprint task.
