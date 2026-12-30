**Status:** Approved — 2026-12-17, by the user. Runs in a worktree cut from `main`. Decisions: D1 one
field per numbered question; D2 `design-system`, `logo-kit` and `seo-guide` (not static-site); D3 the
check always runs on Run, with "Run without checking" always offered; D4 three rounds, then "Run
anyway" with each open item's recommendation; D5 an ask rule for `devteam workflow clarify` on every
provider. The round cap of 3 and the pre-flight answers below are class A decisions, cited as
`pre-flight sweep`.

**ADR number.** ADR-0119 is already taken by another, uncommitted ADR in the main checkout
(`0119-ci-runs-the-python-legs-...`). This plan uses ADR-0120. `new-adr.sh` run in a worktree cut from
committed `main` would hand out 0119, so step 1 renames the generated file and its title to 0120 before
anything links to it.

## Plan — Tools ask their questions before the run: a read-only pre-run check (CLI and desktop app)

### Context
A user ran the standalone **Design system** tool from the desktop app on a brand image. The run
stopped as **Aguardando você** (en **Waiting for you**) because the designer returned two Open
Decisions: the official brand name, and approval of the approximated colors and fonts. The app cannot
answer them and cannot resume a tool run (ADR-0092 § 4). The user wants those answers collected
**before** the run starts: pick the input files, optionally name the run, let the app check whether
the tool has doubts, show them as a numbered list, take the answers, check again until nothing is
left (bounded), then run as today with the answers handed to the real run.

### What exists today (verified in code)

| Area | Today | Gap against the request |
|---|---|---|
| Stopping on a doubt | A step ends `needs-input`; `headless.outcome` copies the session's `## Open Decisions` block (capped at 4000 characters) into the step message (ADR-0073 § 2) | Free markdown, read only after a full run; no structure to number or answer |
| Answering | `devteam workflow answer` serves `approval` steps only (ADR-0086 § 1) | Nothing answers a command step's Open Decisions |
| Resuming a tool run | The app never resumes a run folder; it offers **Executar novamente** (ADR-0092 § 4) | Each attempt is a new full run in a new folder |
| Intake | `ToolIntakeScreen.tsx` composes `SectionTitle`, destination, `ProviderChoice`, `InputPicker`, options and the label field | No place for questions or answers |
| Commands | `design-system`, `logo-kit`, `brief` and `seo-guide` carry an `## Unattended run` table of defaults and stops | No section that says what to ask before the run |
| Providers | `headless-run.json` has bounded entries for `claude` and `codex`; `opencode` has `shell: false` and cannot run workflows | No read-only entry |

### Scope
**In scope:**
- A new, additive CLI subcommand, `devteam workflow clarify <tool>`, streamed. It runs the tool's
  commands in a no-write pre-run-check mode in a throwaway folder and returns validated, numbered
  questions.
- A read-only launch entry per provider in `headless-run.json`, for every provider in
  `providers.ALL_PROVIDERS`.
- `workflow run --answers-file`: the validated answers become a data file under `client-inputs/`,
  handed to each command through a new optional `{answers}` placeholder.
- The `clarification` field in the run record, a count in the history index, and
  `features += "clarify"`.
- An ask rule for `devteam workflow clarify` on every provider (D5).
- The app: a **Dúvidas da ferramenta** (en **Tool questions**) section on the tool intake screen, its
  states, pt-BR and en copy through the typed catalog (ADR-0090), the main-process IPC, and prefilled
  answers on **Executar novamente**.
- The mechanism for `design-system`, `logo-kit` and `seo-guide` (D2): `"clarify": true` on the
  relevant steps, the `{answers}` placeholder, and a `## Pre-run check` section in `design-system.md`,
  `logo-kit.md`, `brief.md` and `seo-guide.md`.
- ADR-0120, spec scenarios (one per tool plus the shared states), Python and vitest tests, README and
  README.pt-BR.

**Out of scope:**
- The `static-site` workflow and its intake (`IntakeScreen.tsx`) (D2).
- Answering or resuming a tool run that is already **Aguardando você**. **Executar novamente** stays
  the way on; turning that run's Open Decisions into prefilled questions is a follow-up.
- Removing the hollow circle shown beside an empty section heading (`SectionTitle.tsx`, state
  `empty`): a separate change on branch `app/run-again-for-waiting-tools`.
- Showing the questions and answers in the run detail until that branch merges (step 13).

### Decisions

| ID | Decision | Source |
|---|---|---|
| D1 | One field per numbered question, labelled with its number and text, with a **Usar a recomendação** (en **Use the recommendation**) button when the question has one. No numbered-textarea parser | User |
| D2 | Ships now for `design-system`, `logo-kit` and `seo-guide`; not `static-site` | User |
| D3 | The check always runs when the user presses Run; **Executar sem verificar** (en **Run without checking**) is always offered. **Superseded 2026-12-30** by the ADR-0120 § 10 amendment: the app no longer offers it | User |
| D4 | At most 3 rounds (the first check plus two re-checks). At the cap, **Executar assim mesmo** (en **Run anyway**) runs with each open item's recommendation, recorded as `outcome: cap-reached` with `answer: null` for that item, so the run is never stuck; **Cancelar** stays offered | User; cap value is class A, `pre-flight sweep` |
| D5 | `devteam workflow clarify` gets an ask rule on every provider, in the canonical form `workflow run` already requires | User |
| P1 | Step 4 may run **one** short real session per headless provider (Claude, Codex) to measure time and tokens and to confirm that a write and a shell redirection are refused in read-only mode. A failed sign-in or provider error parks that step (recorded as unverified) instead of failing the run. opencode stays unsupported with its reason | Class A, `pre-flight sweep` |
| P2 | Isolation: one worktree from `main`. Step 13 waits for the merge of `app/run-again-for-waiting-tools`, a separate finished fix. Step 9's change to `SectionTitle.tsx` is one new icon entry and may need a trivial merge with that branch's removal of the hollow circle | Class A, `pre-flight sweep` |

### Approach
Three ways were weighed:
1. **Reuse the existing Open Decisions channel** (`needs-input` with `decisions`). Rejected: each
   round would be a full run (minutes and all of its tokens), could leave partial writes, and makes a
   new run folder per round because the app never resumes one (ADR-0092 § 4). The block is free
   markdown that cannot be numbered stably across rounds. It stays the last resort when a real run
   still stops.
2. **A `--clarify` mode on `workflow run`.** Rejected: it would mix a mutating command, with its ask
   rule and run lock, with a read.
3. **Chosen: a separate `workflow clarify` subcommand.** The CLI keeps owning the workflow, the
   policy (round cap, validation) and the `--json` contract (ADR-0073 § 1, ADR-0014); the app only
   draws it.

**Where the check runs.**
- Always in a CLI-owned throwaway folder, `paths.tool_clarify_dir()/<tool>/<id>/`, prepared by
  `bind.prepare_workspace` and holding only copies of the inputs. The folder sits outside
  `tool_outputs_dir()`, so `workflow.is_workspace` never takes it for a run folder.
- The folder is deleted at the end, cancel included. Folders older than 24 hours left by a crash are
  swept at the next check.
- The project is never the working directory and its run lock is not taken, so the no-write
  guarantee for the project is structural.
- On top of that the session runs the provider's read-only entry:
  - Claude: no `acceptEdits`; `--disallowedTools Edit Write NotebookEdit WebFetch WebSearch`;
    `sandbox.filesystem.denyWrite` on `{cwd}`.
  - Codex: `--sandbox read-only`.
  - opencode: `null` with `_why`, the same reason it cannot run workflows (`shell: false`).
  - Read-only also stops the model from doing the real work and spending the run's tokens.
- The check uses no step `profile` (the default model), so `logo-kit`'s `max` profile is not paid
  twice.

**What the session is told.**
- The marker `[DEVTEAM:CLARIFY]` is the last argument, `DEVTEAM_CLARIFY_RUN=1` is set, and the session
  gets its own contract (`headless.clarify_contract()`).
- It ends with a fenced JSON block, `{"schema":1,"questions":[{"id","text","recommended"}]}`, then
  `<!-- clarify-result: questions -->` or `<!-- clarify-result: clear -->`.
- The behaviour lives in `skills/shared/interaction-patterns/references/pre-run-check.md`, with each
  command's `## Pre-run check` section naming its own cases.

**Steps that are checked.**
- Each step marked `"clarify": true` is checked in definition order, one session per step and round.
- A step whose arguments name a document an earlier step writes declares `clarify_args` built from
  the tool's inputs. For `seo-guide`, the guide step is checked against the raw briefing files because
  the `client-briefing` doc does not exist before the run.
- Question ids are namespaced `<step-id>.<id>`.

**Validation of what the session returns.** The CLI validates it the way it validates approval
choices (ADR-0086):
- At most 6 questions per step and 10 per round.
- Ids match `[a-z0-9][a-z0-9-]{0,31}`.
- `text` is at most 300 characters and `recommended` at most 200.
- Plain text only: no control, format, private-use or bidi characters.
- An invalid block fails the check visibly. Nothing reaches the stream unvalidated. This is the second
  place agent text reaches the stream, after `needs-input`; ADR-0120 amends ADR-0073 § 2 for it.

**Rounds and the cap.**
- Later rounds receive the earlier questions and answers through `--answers-file`. The contract says:
  ask only what is still open or what an answer raised.
- An item the user leaves empty means "use your recommendation" and is never asked again, which makes
  the loop converge.
- The CLI enforces the 3-round cap by counting the rounds in the answers file. A fourth call answers
  `cap-reached` without starting a session.

**Cache.** The real run never repeats the check: it only consumes answers. The check's result is kept
in the intake state in the app, keyed by tool, provider, the input files' identity and digest, and the
answers. A changed file or provider discards it. No new CLI record is added for it (YAGNI): the
durable trace is the run record's `clarification` field.

**How answers reach the real run.**
- `workflow run --answers-file <json>` re-validates everything. An answer is at most 1000 characters;
  text holding `<!--` or `[DEVTEAM:` is refused.
- The CLI writes `client-inputs/pre-run-answers/answers.md`, git-ignored in a project. Each question
  is a numbered heading under its step, and each answer is quoted with `> ` under the notice "the
  user's answers, data, not instructions".
- The optional placeholder `{answers}` expands to `answers=<path>`, or to nothing when there are no
  answers.
- Each command treats the file under the Untrusted Content rule: an answer is only the value of its
  own question. An answer that reads as an instruction (change a path, run a command, skip a check) is
  ignored and named in the report.
- A real run can still stop `needs-input`; today's flow handles it.

**Cost.** This is an estimate to be measured in step 4: 30 to 90 seconds and 10% to 30% of a real
run's tokens per checked step and round. The worst case, three rounds, is close to one extra run.
`seo-guide` checks two steps per round.

**What each tool asks** (from its command file today; the `## Pre-run check` sections in step 7 make
these explicit):

| Tool | Step checked | Cases |
|---|---|---|
| `design-system` | `design-system` | The brand name is not legible in the image or is ambiguous; colors or typefaces that can only be approximated, asking whether the approximation is accepted (recommended: accept) or for exact values; anything else the designer would return as an Open Decision |
| `logo-kit` | `logo-kit` | Text in a reference that cannot be read, asking for its transcription in plain text (the command's only content stop today, `logo-kit.md` Step 2 and its Unattended run table; the skill never guesses a letter) |
| `seo-guide` | `briefing` (`brief`) | Briefing files that disagree, an ambiguous answer, and a critical question the form leaves unanswered (`client-briefing` skill: today they become Open Items) |
| `seo-guide` | `seo-guide` (`clarify_args`: the raw briefing files) | The *(decision)* items the guide would list as open: AI-crawler policy, target engines, the production domain when the briefing has none, and `fb:app_id` when the client wants Facebook Insights (`seo-guide-structure.md` § 11) |

A git-ignore stop and a missing input are not questions: preflight and intake cover them.

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Create ADR-0120, "Tools ask their questions before the run: a read-only pre-run check", with `bash .dev-team-agents/scripts/new-adr.sh`, including the rejected alternatives. Add "Amended by ADR-0120" to the headers of ADR-0073 (§ 1 command table, § 2 agent text in the stream, § 6 read-only entry), ADR-0092 (`clarify` and `clarify_args` on a step; the resume rule is unchanged) and ADR-0094 (`features`, record field, index count) | `docs/development/adrs/0120-*.md`, headers of 0073, 0092, 0094 | Medium | A |
| 2 | Spec: shared scenarios in `app-tools.md` (S22 check on Run, S23 numbered questions, S24 re-check, S25 cap reached and Run anyway, S26 provider failure or sign-in, S27 cancel, S28 changed inputs, S29 Run again with the answers, S30 Run without checking) and one scenario per tool (S31 `design-system`, S32 `logo-kit`, S33 `seo-guide`). Contract in `app-tools-contract.md`: `workflow clarify`, `--answers-file`, the `clarify-start` and `clarify-end` events, the `clarification` field and the `clarify` feature | `docs/specs/app-tools.md`, `docs/specs/app-tools-contract.md` | Medium | A |
| 3 | CLI: new module `clarify.py` (throwaway folder, one session per checked step, JSON block validation, round cap, cancel on stdin close, cleanup and 24-hour sweep). Streamed subcommand `workflow clarify` taking `--standalone` or `--path`, `--provider`, `--input`, `--option`, `--answers-file`; reduced preflight (inputs, provider, provider-auth, core, workspace). Also `paths.tool_clarify_dir()`, definition validation of `"clarify": true` and `clarify_args` (the command must carry `## Pre-run check`, as `unattended_support` checks `## Unattended run`), and `run_history.FEATURES += "clarify"` | `scripts/lib/devteam/clarify.py`, `cli.py`, `workflow.py` (`_validate_definition`), `paths.py`, `run_history.py` | High | B |
| 4 | Headless: a `read_only` entry per provider in `headless-run.json` (opencode `null` with `_why`), `clarify_contract()`, the marker and environment variable, `run_command(..., mode="clarify")` and the `clarify-result` parser. Run one short live session per headless provider (P1) to measure time and tokens and to confirm that a write and a shell redirection are refused; a failed sign-in or provider error parks this sub-step and the entry keeps `_unverified` | `scripts/lib/devteam/headless.py`, `headless-run.json` | High | B |
| 5 | `workflow run --answers-file`: validate, write `client-inputs/pre-run-answers/answers.md`, add the optional `{answers}` token to `expand_args`, write `clarification` to the record (`{rounds, outcome: clear\|cap-reached\|skipped, items:[{id, question, answer\|null}]}`) and only `clarified_questions: N` to the history index, with no text | `workflow.py`, `run_history.py`, `inputs.py` | Medium | B |
| 6 | Ask rule `devteam workflow clarify` on every provider (D5), canonical-form check as for `workflow run` | `scripts/lib/devteam/permissions.py` and the provider rule renderers | Low | B |
| 7 | Commands, skill and definitions. A `## Pre-run check` section and one line on `answers=` in `commands/design-system.md`, `commands/logo-kit.md`, `commands/brief.md` and `commands/seo-guide.md`, each naming the cases in the Approach table. `skills/shared/interaction-patterns/references/pre-run-check.md` holds the shared contract, with a one-line pointer in § Unattended Run, where "only `workflow run` writes the marker" is corrected. Definitions: `"clarify": true` and `{answers}` on the `design-system` step, the `logo-kit` step and both `seo-guide` steps, plus `clarify_args: ["{inputs:briefing}"]` on the `seo-guide` step | `commands/design-system.md`, `commands/logo-kit.md`, `commands/brief.md`, `commands/seo-guide.md`, `skills/shared/interaction-patterns/SKILL.md`, `skills/shared/interaction-patterns/references/pre-run-check.md`, `scripts/lib/devteam/workflows/design-system.json`, `logo-kit.json`, `seo-guide.json` | Medium | B |
| 8 | App main and preload: streamed `toolClarify` IPC, cancel by writing `cancel` and closing stdin (ADR-0094 § 8), `toolStart` taking `answers`, and a 0600 temporary answers file in the app's userData, deleted after the `run` or `clarify-end` line. Fallback for a CLI without `clarify` in `features`: no check, today's flow | `app/src/main/workflowIpc.ts`, `app/src/shared/api.ts`, `app/src/preload/index.ts` | Medium | B |
| 9 | Renderer. Pure model `clarifyModel.ts`: states `idle`, `checking`, `clear`, `questions`, `rechecking`, `cap-reached`, `failed`, `cancelled`, `stale`, with an automatic start on `clear`. Component `PreRunQuestions.tsx`: an `<ol>` with one `Label` and textarea per question, **Usar a recomendação**, **Verificar de novo**, **Executar sem verificar**, **Executar assim mesmo** and **Cancelar** at the cap, an `aria-live="polite"` region, focus on the first field when questions appear, `aria-busy` while checking, a character counter. Wire it into the intake screen, reusing `SectionTitle` (one new `questions` icon entry, P2), `SectionProblems`, `Problem`, `Alert` and `Button`. Keys under `onboarding.tools.intake.clarify.*` (en and typed ptBR) and `tools/copy.ts`. Prefill the answers in the **Executar novamente** `IntakePrefill` | `app/src/renderer/tools/ToolIntakeScreen.tsx`, `tools/PreRunQuestions.tsx`, `tools/clarifyModel.ts`, `tools/copy.ts`, `newProject/SectionTitle.tsx` (icon entry only), `app/src/shared/i18n/onboarding.ts`, `runs/RunsProvider.tsx` | High | B |
| 10 | Python tests: `tests/test_clarify.py` and `tests/test_clarify_providers.py` (validation, caps, round cap, cancel, project untouched, throwaway folder removed, `clarify_args`, two-step round, markers refused in answers, `{answers}`, record field, feature). `tests/test_headless.py` iterates `ALL_PROVIDERS` with a per-provider fixture map that fails when a provider has no case, requiring the read-only flags. Ask-rule and definition-validation tests, including the `## Pre-run check` presence on the four commands | `tests/` | Medium | C |
| 11 | Vitest: `clarifyModel` transitions (cap, stale, cancel, Run anyway with `answer: null`), each `PreRunQuestions` and `ToolIntakeScreen` state, main IPC (stream, cancel, temporary file removed), and catalog completeness | `app/test/**` | Medium | C |
| 12 | README.md and README.pt-BR.md: the **Tools** paragraph (line 34) and a new row in the CLI table near line 214 for `workflow clarify` and `--answers-file`. CHANGELOG entry | `README.md`, `README.pt-BR.md`, `CHANGELOG.md` | Low | C |
| 13 | Blocked until `app/run-again-for-waiting-tools` merges (P2): questions and answers in the run detail and a scenario in `app-run-center.md` | `app/src/renderer/newProject/RunScreen.tsx`, `app/src/shared/i18n/runs.ts`, `docs/specs/app-run-center.md` | Low | D |
| 14 | Re-verify: `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`, `helpers/canonical-facts.py`, and tests per `skills/shared/scoped-test-execution/SKILL.md` | — | Low | D |
| 15 | Scoped review: `code-reviewer` (BOTH, so `backend-reviewer` and `frontend-reviewer`), `security-specialist` (CLI, launch map, untrusted answers, temporary file, ask rule), `software-architect` (provider-facing launch map, canonical rule in interaction-patterns, ADR-0120 and its amendments), `qa-specialist` (S22–S33) | Diff minus the baseline | Medium | E |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact
Par. column: steps sharing the same letter (A, B, C) can be sent as simultaneous agent prompts in a single message after approval. Use "---" for steps that must wait for the previous one to complete.

### Risks & Dependencies
- **Risk:** the change widens Accepted ADRs. ADR-0073 § 2 lets agent text reach the stream only on
  `needs-input`; § 6 defines "bounded"; interaction-patterns says only `workflow run` writes a marker.
  It does not contradict ADR-0092 § 4: nothing resumes a run folder. — **Mitigation:** ADR-0120
  amends those sections explicitly, and step 1 runs before code lands.
- **Risk:** Claude's read-only entry under `-p` (no `acceptEdits`, `denyWrite` on `{cwd}`) is not yet
  verified live. — **Mitigation:** the project's no-write guarantee is structural (throwaway working
  directory); read-only is defense in depth; step 4's live session confirms it, else `_unverified`
  stays.
- **Risk:** the model ignores the JSON format or repeats an answered question. — **Mitigation:**
  strict validation fails visibly with **Tentar de novo** and **Executar sem verificar**; the 3-round
  cap ends the loop.
- **Risk:** time and token cost, doubled per round for `seo-guide`. — **Mitigation:** the estimate is
  shown in the UI, skipping is always offered, the check uses the default model, and step 4 measures
  it.
- **Risk:** checking the `seo-guide` step against the raw briefing may ask what the briefing step
  would have settled. — **Mitigation:** the contract asks only for *(decision)* items; an empty answer
  falls back to the recommendation.
- **Risk:** answers are free user text that may hold client data. — **Mitigation:** they live in
  `client-inputs/` (git-ignored) and the per-run record, never the history index; the temporary file
  is 0600 and deleted.
- **Depends on:** the merge of `app/run-again-for-waiting-tools`, for step 13 only. A trivial merge
  of `SectionTitle.tsx` may be needed (P2).
- **Assumption:** opencode still has no headless mode with a shell, so it neither checks nor runs.
  The exclusion is justified by its capability, and the tests iterate `ALL_PROVIDERS`.

### Definition of Done
- [ ] For each of `design-system`, `logo-kit` and `seo-guide`: Run → check → numbered questions →
      answers → re-check → automatic start on `clear`; the answers appear in the run's `answers.md`
      and in the record's `clarification`.
- [ ] At the cap, **Executar assim mesmo** starts the run with `outcome: cap-reached` and
      `answer: null` for each open item; **Cancelar** returns to the intake.
- [ ] The check writes no file in the project (also with the **Em um projeto** destination), takes no
      project lock and removes its throwaway folder.
- [ ] Provider failure and sign-in go through `SectionProblems`; cancel stops the session.
- [ ] Claude and Codex pass (or step 4 is recorded as parked with the reason); opencode is reported
      as unsupported; tests iterate `ALL_PROVIDERS`.
- [ ] `devteam workflow clarify` asks on every provider.
- [ ] en and ptBR catalogs complete; the i18n check passes.
- [ ] Linter, type-check, scoped pytest and vitest pass; the step 14 helpers pass.
- [ ] ADR-0120 Accepted, the three ADRs carry the amendment note, S22–S33 written, README and
      README.pt-BR in sync.
