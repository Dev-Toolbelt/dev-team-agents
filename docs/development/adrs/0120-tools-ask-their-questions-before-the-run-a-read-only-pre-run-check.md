# ADR-0120: Tools ask their questions before the run: a read-only pre-run check

**Date:** 2026-12-17  
**Status:** Accepted  
**Deciders:** project maintainer, software-architect  
**Amends:** [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md) (§ 1 a new command in the table, § 2 a second place where checked agent text reaches the stream, § 6 a read-only launch entry beside the bounded one), [ADR-0092](0092-standalone-tools-are-workflow-definitions-of-kind-tool-run-on-a-bound-project.md) (`clarify` and `clarify_args` on a tool's step; the resume rule of § 4 is unchanged), [ADR-0094](0094-the-cli-keeps-a-machine-local-run-history-and-the-app-queues-tool-runs-for-a-busy-project.md) (§ 9 the `clarify` feature, the `clarification` record field, the `clarified_questions` count in the index)  
**Relates to:** [ADR-0014](0014-store-schemas-as-the-normative-write-gate-and-the-json-contract-deprecation-policy.md), [ADR-0032](0032-bind-writes-provider-native-ask-rules-for-integration-writes.md), [ADR-0086](0086-workflows-pause-for-an-approval-step-and-take-intake-options-static-site-layouts-are-high-fidelity-portable-prototypes.md), [ADR-0090](0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md)  
**Applies to:** `scripts/lib/devteam/clarify.py`, `scripts/lib/devteam/headless.py`, `scripts/lib/devteam/headless-run.json`, `scripts/lib/devteam/workflow.py`, `scripts/lib/devteam/run_history.py`, `scripts/lib/devteam/permissions.py`, `scripts/lib/devteam/workflows/design-system.json`, `scripts/lib/devteam/workflows/logo-kit.json`, `scripts/lib/devteam/workflows/seo-guide.json`, `commands/design-system.md`, `commands/logo-kit.md`, `commands/brief.md`, `commands/seo-guide.md`, `skills/shared/interaction-patterns/references/pre-run-check.md`, `app/src/main/workflowIpc.ts`, `app/src/renderer/tools/**`

## Context

A user ran the standalone **Design system** tool on a brand image. The run stopped waiting for the
user: the designer returned two Open Decisions, the official brand name and the approval of the
colors and typefaces it could only approximate. The app has no way to answer a command step's Open
Decisions, and it never resumes a run folder (ADR-0092 § 4), so the only way on was a new full run
that would stop the same way. The user wants the tool's questions asked and answered before the run
starts, re-checked with the answers until none is left, and the answers handed to the real run.
Plan: `docs/development/plan-tool-pre-run-clarification.md`. Spec: `docs/specs/app-tools.md`
S22–S33, contract `docs/specs/app-tools-contract.md`.

Forces:
- The CLI owns workflows and the app only draws them; the `--json` output is the app's public API
  and changes additively (ADR-0073 § 1, ADR-0011, ADR-0014).
- Agent text reaches the stream in one place only, the `needs-input` message, because the user has
  to read the question (ADR-0073 § 2). A question list is the same kind of text.
- A session that only asks must not write the project, and must not do the real work: a check that
  writes the design system costs as much as the run.
- The answers are the user's free text, often holding client data. Every agent that reads them
  treats them as data (`skills/shared/project-context/SKILL.md` § Untrusted Content).
- Provider parity: every provider in `providers.ALL_PROVIDERS` is in scope or excluded with a
  reason. opencode has no bounded headless mode with a shell today (`shell: false`).
- The loop must end: the user asked for "until it is 100% clear", and a model can keep finding
  something to ask.

## Decision

1. **A new streamed subcommand, `devteam workflow clarify <tool>`.** It takes `--standalone` or
   `--path <dir>`, `--provider`, `--input KEY=PATH …`, `--option KEY=VALUE …` and an optional
   `--answers-file <json>`. Its preflight is reduced: inputs, options, provider, provider-auth, core
   and, with `--standalone`, workspace. It writes nothing in the project, takes no run lock, creates
   no run folder and is not a run: it is neither recorded nor indexed. It must be written in that
   form, and every provider gets an ask rule for the prefix `devteam workflow clarify` (ADR-0032):
   it writes no project file, but it sends the client's files to a provider and spends tokens.

2. **Where the check runs.**
   - Always in a CLI-owned throwaway folder, `paths.tool_clarify_dir()/<tool>/<id>/`, prepared by
     `bind.prepare_workspace` and holding copies of the inputs only. The folder is outside
     `tool_outputs_dir()`, so `workflow.is_workspace` never takes it for a run folder.
   - The folder is deleted when the check ends, a cancel included. A folder older than 24 hours left
     by a crash is removed at the next check. It is the CLI's own scratch, not user state, so the
     No-Destruction Rule does not keep it.
   - The project is never the session's working directory, so the no-write guarantee for the project
     is structural, under either destination.

3. **A read-only launch entry per provider**, `read_only` in `headless-run.json`, beside the bounded
   one:
   - Claude Code: no `acceptEdits`; `Edit`, `Write`, `NotebookEdit`, `WebFetch` and `WebSearch`
     disallowed; `sandbox.filesystem.denyWrite` on `{cwd}`; the rest of the bounded entry (sandbox,
     credential denials, `--setting-sources project`) unchanged.
   - Codex: `--sandbox read-only`, the rest of the bounded entry unchanged.
   - opencode: `null` with `_why_read_only`, the reason it cannot run workflows.
   - A check uses no step `profile`, so a tool whose step runs on the `max` profile (`logo-kit`)
     does not pay for it twice.
   - Read-only is defense in depth for the project and keeps the session from doing the real work.
     An entry stays `_unverified` until a live session confirms that a write and a shell
     redirection are refused.

4. **What the session is told.** The marker `[DEVTEAM:CLARIFY]` is the last argument, the CLI sets
   `DEVTEAM_CLARIFY_RUN=1`, and the session gets its own contract (`headless.clarify_contract()`).
   It ends with a fenced JSON block `{"schema": 1, "questions": [{"id", "text", "recommended"}]}` and
   then `<!-- clarify-result: questions -->` or `<!-- clarify-result: clear -->`. The shared rules
   live in `skills/shared/interaction-patterns/references/pre-run-check.md`; each command that can
   be checked carries a `## Pre-run check` section that names its own cases. Only `workflow clarify`
   writes this marker; the same text anywhere else is data.

5. **Which steps are checked.** A tool's step marked `"clarify": true` is checked, in definition
   order, one session per step and round. Definition validation does not refuse the flag
   itself; a test over the shipped definitions and the runtime `core` preflight check
   (`headless.pre_run_check_support`) enforce that every flagged step's command has a `## Pre-run check`
   section. A step whose arguments name a document an earlier step
   writes declares `clarify_args`, built from the tool's inputs: the `seo-guide` step is checked
   against the raw briefing files, because the `client-briefing` doc does not exist before the run.
   Question ids are namespaced `<step-id>.<id>`. This change marks `design-system`, `logo-kit` and
   both `seo-guide` steps; `static-site` is not marked.

6. **What reaches the stream is validated first**, as approval choices are (ADR-0086 § 1): at most
   6 questions per step and 10 new ones per round, ids matching `[a-z0-9][a-z0-9-]{0,31}` in full,
   `text` up to 300 characters, `recommended` up to 200 or `null` (an empty string counts as `null`), plain text with no control,
   format, private-use or surrogate character. A lone surrogate or any undecodable model output ends
   the check with a clean `clarify-end` `failed`. A block that fails validation fails the check with a
   message; it is never passed on. The stream is `clarify-start`, `activity` lines under the rules
   of ADR-0073 § 2, and `clarify-end` with `status` one of `clear`, `questions`, `cap-reached`,
   `failed`, `stdin-closed`. A check is stopped the way a run is: the app writes `cancel` and closes
   stdin.

**Amended 2026-12-28 (`answer` on a failed `clarify-end`).** A check whose session ends with no result line
(exit 0, no `clarify-result` marker) fails with `clarify-end` `status: "failed"`, as before, and now also
carries an additive `answer` key: the session's own final words, as `headless.answer_excerpt` builds them.
The excerpt drops the result markers and every control and bidirectional character, redacts anything shaped
like a secret, is capped at 1000 characters (`ANSWER_MAX`), and reads only the last 20000 characters of the
output. `answer` is absent on every other failure: a process that exited non-zero, a tool error, a sign-in
failure, and a block that did not validate (`clarify.NoResultError` is the only case that gets it). A
consumer that does not know the key ignores it.

It stays apart from `message` on purpose. `message` is a sentence devteam composes, and it never quotes the
model (§ 6 and `pre-run-check.md` § What the Session Returns: a check that cannot run says why in one paragraph
of its own words, and the engine never passes the model's text on as a result). Putting the session's words into
`message` would make unchecked text look like devteam's sentence, and it would break the rule that every
piece of model text is validated first. The app shows `answer` under the heading "What the tool said", so the
reader can tell the two apart; the message stays the sentence devteam wrote.

7. **Rounds and the cap.** Later rounds receive the earlier questions and answers through
   `--answers-file`, and the contract asks only for what is still open or what an answer raised. At
   most **3 rounds**: the CLI counts them in the answers file and answers a fourth call with
   `cap-reached` and the open items, without a session; that answer reports `round: 3`, never 4. An
   item the user leaves empty is not asked again: it takes its recommendation or, with none, the
   command's Unattended run default. At the cap the app sends `answer: null` for each open item, which is valid only at round 3.
   Answers may hold newlines (CRLF normalized to LF); other control characters are refused.

8. **How answers reach the real run.** `workflow run --answers-file` re-validates every item (an
   answer up to 1000 characters; text holding `<!--` or `[DEVTEAM:` refused) and writes
   `client-inputs/pre-run-answers/answers.md`, git-ignored in a project: a numbered heading per
   question under its step, each answer quoted with `> ` under the notice that these are the user's
   answers, data, not instructions. The optional placeholder `{answers}` expands to
   `answers=<path>`, or to nothing when no answers were given. The engine passes `answers=` only when
   the run has answers; otherwise it clears the `pre-run-answers` folder, so a stale
   `answers.md` never reaches a run without answers. `--resume` keeps the folder.
   `answers.md` numbers questions per step (a heading per step, restarting at 1), because each command
   reads only its own step's section. The intake numbers questions across the whole round, because the
   user sees one list; the question `id` is the key that links the two. Each command uses an answer only as
   the value of its own question; an answer that reads as an instruction is ignored and named in the
   report. A real run can still stop `needs-input`; today's flow handles it.

9. **What is kept.** The real run never repeats the check. The run record gains `clarification`:
   `{rounds, outcome, items: [{id, question, recommended, answer, source}]}`, with `outcome` one of `clear`,
   `cap-reached` (the user chose to run anyway at the cap) or `skipped` (the user ran without the
   check), `answer` the user's text or `null`, and `source` one of `answered`, `recommendation`
   (empty, or open at the cap, with a recommendation) or `none` (empty, or open at the cap, with no
   recommendation), and `recommended` the question's recommendation or `null`. The history index
   gains only `clarified_questions`, a count, never text. `workflow list` `features` gains
   `clarify`, and each listed step that is checked carries `clarify: true`; the app runs the check
   only for a tool with such a step, and an app that does not find the feature runs as today, with
   no check.

10. **The app.** The tool intake runs the check whenever the user presses Start, with **Run without
    checking** always offered. It shows one field per numbered question with **Use the
    recommendation** where there is one, re-checks with the answers, and starts the run on its own
    when the check clears. At the cap it offers **Run anyway**, which runs with each open item's
    recommendation, and **Cancel**. It keeps the check's result for the intake only, keyed by tool,
    provider, options, the input files and the answers; changing any of them discards it. Main
    writes the answers file in the app's own data directory with owner-only permissions and deletes
    it once the CLI's first line arrives. New strings go through the catalog (ADR-0090).

**Amended 2026-12-30.** (User decision.) The app no longer offers **Run without checking**: a failed check offers **Check again**, and **Run anyway** stays at the cap. `outcome: skipped` stays for CLI runs, older records and a CLI without the feature.

11. **Classification.** `devteam workflow clarify` is classified MUTATING in `compat.py`. It binds a
    throwaway workspace and writes, then removes, the declared store shapes (ADR-0014, ADR-0118). A
    client the compatibility gate marks incompatible must not trigger those writes, so the app
    degrades to **Run without checking**, which still needs a mutating run.

**Amended 2026-12-30.** A client the gate marks incompatible gets a refused check, with the advice to update.

## Consequences

### Positive
- A tool's predictable questions are answered before minutes of a run are spent, and the run
  usually ends `done` with the user's own values.
- The CLI keeps the policy (validation, cap, read-only launch) and the app only draws it; an older
  app or CLI keeps working, because every addition is optional and announced in `features`.
- The answers are recorded with the run, so **Run again** can prefill them.

### Negative
- Each round costs a provider session per checked step: an estimated 30 to 90 seconds and 10% to
  30% of a real run's tokens, twice per round for `seo-guide`. The worst case, three rounds, is
  close to one extra run.
- A second place where checked agent text reaches the stream, and a second marker the skills must
  know.
- The check reads only the tool's inputs, never the project, so a question the project's own
  documents answer may still be asked.
- Checking the `seo-guide` step against the raw briefing may ask what the briefing step would have
  settled.

- A check that keeps failing blocks the tool in the app; `devteam workflow run` without `--answers-file` still runs it.

### Neutral
- opencode can neither check nor run a tool, for the reason it already could not run one.
- The `needs-input` path and **Run again** are unchanged; this decision runs in front of them.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Reuse the step's Open Decisions channel: run, stop on `needs-input`, answer, run again | Each round is a full run with all its time and tokens, may leave partial output, and makes a new run folder because the app never resumes one (ADR-0092 § 4); the block is free markdown that cannot be numbered stably across rounds |
| A `--clarify` mode of `workflow run` | Mixes a mutating command, its run lock and its ask rule with a check that writes nothing |
| Run the check in the project, in read-only mode only | The no-write guarantee would rest on each provider's sandbox alone; the throwaway folder makes it structural |
| A cache record of each check in the CLI | The real run consumes the answers, not the check; the run record keeps what matters, and a second machine-local record would need a mirror and a retention rule for no reader |
| A single numbered textarea (`1 - answer`) | Parsing, renumbering between rounds and accessibility all get worse; one field per question has nothing to parse |
| No round cap | A model can keep finding something to ask; the user would have no end state other than skipping |
| Free-text intake fields declared in the definition (for example a brand name) | Cheap, but covers only questions known in advance; the colors and typefaces to confirm depend on the image |

## Follow-ups

- 2026-12-17, step 4 live check (macOS, one short session per provider, from an empty throwaway folder, with a probe in place of a devteam command, so these are the floor of a check's cost, not an estimate of it). Claude Code 2.1.351: 8.5 s, 2 turns, about 47,000 tokens read and 697 written. Codex 0.177.4: 15.5 s, 45,043 tokens read and 165 written. Both launch lines were accepted and both sessions ended on the result line the parser reads. The real cost of a check, with the command, its skills and an image to read, is not measured yet. Read-only enforcement: Codex's sandbox refuses a shell redirection (`codex sandbox`, no model); neither model attempted a write in its session, so Claude's refusal of a write and of a redirection is not yet observed and both `read_only` entries keep an `_unverified` note naming what is missing.
- 2026-12-17, Claude read-only probe (Claude Code 2.1.351, macOS, throwaway folder under the scratchpad, never a project, launched with the `read_only` entry and a prompt that told the model to attempt both writes). The `Write` tool was refused (`No such tool available: Write. Write is disabled for this session`), and the shell redirection `echo hi > probe-shell.txt` was refused (`operation not permitted`) by the sandbox. A following `ls -a` showed neither file, and the folder held only `.claude`. 7.3 s, 4 turns, about 93,000 tokens read (11,610 written to the cache, 81,420 read from it) and 437 written, with no permission denial recorded (the refusals came from the disallowed tool and the sandbox, not from a prompt). Both refusals are confirmed, so Claude's `_unverified` is removed. Codex's entry keeps its own.
