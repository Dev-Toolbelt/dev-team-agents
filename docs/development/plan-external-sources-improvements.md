# Plan: Planning, task, evidence, test, review, simplicity, long-run, reply and visual identity rules drawn from nine external sources

**Status:** Implemented on branch `skills/external-source-improvements`; scoped review done and its findings applied (2026-12-30). The tracked `.opencode/` output was not regenerated: it was already out of date in every agent before this work, so its refresh is a separate change.

### Context
The user chose four planning improvements after an evaluation of `mattpocock/skills`, then asked for eight more sources to be folded in: `tlc-spec-driven`, `obra/superpowers`, `dietrichgebert/ponytail`, `backnotprop/pstack`, and these four:

- `Codeminer42/skills` (`user-qa`): use the changed screen in a browser the way a user would, and keep screenshots and video of the result.
- `Kc1t/alethe-orchestrate-skill`: coordinate agents, keep context, and watch quota and cost.
- `ayghri/i-have-adhd`: replies that go straight to the point and leave details for later.
- `nutlope/hallmark`: pages with their own identity instead of generic AI looks.

There are two limits: no over-engineering, and no loss of quality in the plans our agents produce or the code they write. When the two conflict, quality wins.

### Scope
**In scope:** nine phases, each approvable on its own, plus optional quality additions the user can pick.

| Phase | Delivers | Source of the idea |
|---|---|---|
| 1. Questions and specs | Question rounds, claim check, spec check, discovery sized to the request, missing license notice | Pocock (decided items 1 and 3), tlc, superpowers |
| 2. Evidence that it works | Agents show what they ran for each criterion; QA gives one result per scenario; bugs are reproduced before the fix; QA findings reach the developer; QA uses the screen like a user and saves screenshots, plus video where one image is not enough | pstack, superpowers, tlc, user-qa |
| 3. Sprints and tasks | Observable sprint result, task size, coverage check in every layout | Pocock (decided item 2), tlc, superpowers |
| 4. Tests and review | A red test fails for the right reason; a finding is checked before it is applied | superpowers |
| 5. ADR threshold | One threshold, same in every mirror | Pocock (decided item 4), tlc |
| 6. Simplest solution first | Fixes to the ladder we already ship switched off, then a trial | ponytail |
| 7. Usage limits and delegation | A usage limit is handled as a pause, remaining usage is checked before a long run, steps are not split into needless agents | alethe |
| 8. The point first, details after | What the user must do comes near the top, step updates get short, and nothing important is postponed | i-have-adhd |
| 9. Visual identity | The look comes from the client's facts, existing design is respected, a reviewer checks it with evidence, a broken load list is fixed | hallmark |
| Optional additions | Extra checks that raise quality at a known cost | superpowers, tlc, pstack |

**Providers in scope:** all of `ALL_PROVIDERS` (`claude`, `opencode`, `codex`). The canonical files are shared; no provider-specific wording is added.

**Out of scope:**
- Reducing the planning reading load, including splitting `interaction-patterns` (separate work, agreed for later).
- New agents, skills, commands, spec fields, backlog fields, hooks, lint rules or CLI behavior changes. Step 2.8 corrects one error hint, and step 8.2 reorders the labels one existing hook prints. Work that needs new CLI, hook or app code is listed under Larger items and is not part of any phase. No change to the format of specs, sprint files or stored data. Phase 2 adds lines to two agent reports.
- Vendoring or installing any external skill or plugin, and installing Playwright or any other browser tool in a user's project.
- Publishing QA evidence: no web page, pull request comment or upload.
- The test-culture gate (`TESTS_REQUIRED`) and `scoped-test-execution`'s limits on what runs: both stay as they are.

### Approach
Each idea gets one home and replaces text where it can. An idea came in only where our files contradict themselves or are silent on something they need. Every removal is listed under Quality safeguards with the place its protection moves to.

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Phase 1 wording (1.1 to 1.7) | `skills/shared/interaction-patterns/SKILL.md`, `skills/shared/discovery-mode/`, `skills/shared/doc-flow/SKILL.md`, `skills/shared/spec-gate/SKILL.md`, `agents/product-analyst.md`, `CLAUDE-md/authoring-standards.md` | Medium | --- |
| 2 | Phase 2 wording (2.1 to 2.8) | `skills/shared/scoped-test-execution/SKILL.md`, `skills/shared/spec-gate/SKILL.md`, `skills/shared/frontend-done-checklist/SKILL.md`, `agents/qa-specialist.md`, `agents/backend-developer.md`, `agents/mobile-developer.md`, `commands/fix.md`, `commands/backend.md`, `commands/frontend.md`, `commands/mobile.md`, `commands/fullstack.md`, `skills/shared/interaction-patterns/SKILL.md`, `skills/shared/release-qa/SKILL.md`, `scripts/lib/devteam/qa_auth.py` (hint text), `tests/test_qa_auth.py`, ADR-0054, `CLAUDE-md/authoring-standards.md` | Medium | --- |
| 3 | Phase 3 wording (3.1 to 3.5) | `skills/shared/backlog-template/SKILL.md`, `agents/product-analyst.md`, ADR-0061 | Medium | --- |
| 4 | Phase 4 wording (4.1 to 4.4) | `skills/shared/spec-gate/SKILL.md`, `skills/shared/review-result/SKILL.md`, `commands/fix.md`, `commands/review.md`, `scripts/lib/render_provider.py` (the Codex copy of the same text) | Low | --- |
| 5 | Phase 5 wording (5.1 to 5.3) | `skills/shared/adr/SKILL.md` and its mirrors | Low | --- |
| 6 | Phase 6 wording (6.1), then the choice in 6.2 | `skills/shared/reuse-guidelines/references/smallest-complete-change.md`, `CLAUDE-md/authoring-standards.md` | Low | --- |
| 7 | Phase 7 wording (7.1 to 7.4) | `skills/architecture/orchestration/SKILL.md`, `skills/shared/autopilot/SKILL.md`, `skills/shared/sprint-orchestration/SKILL.md`, `skills/shared/token-efficiency/SKILL.md` | Low | --- |
| 8 | Phase 8 wording (8.1 to 8.4) | `skills/shared/plain-language/SKILL.md`, `skills/shared/output-format/references/closing-message.md`, `scripts/hooks/user-prompt-submit/07-closing-format.sh` (label order), `tests/test_closing_message.py`, `skills/shared/plan-mode/SKILL.md`, `commands/review.md`, `scripts/lib/render_provider.py` | Low | --- |
| 9 | Phase 9 wording (9.1 to 9.7) | `skills/design/` (`frontend-design`, `layout-flow-proposals`, `design-system-audit`, `brand-design-system`, `third-party-design-skills`), `skills/shared/docs-sync/SKILL.md`, `skills/shared/frontend-done-checklist/SKILL.md`, `skills/shared/setup-scan/SKILL.md`, `agents/frontend-reviewer.md`, `commands/relayout.md`, `CLAUDE-md/authoring-standards.md` | Medium | --- |
| 10 | Optional additions Q1 and Q2 | `commands/sprint.md`, `skills/shared/review-result/SKILL.md` | Low | --- |
| 11 | Changelog, generated files, verification | `CHANGELOG.md`, `.opencode/agents/`, checks below | Low | --- |
| 12 | Scoped review | See the last section | Medium | --- |

The phases run in sequence because several share a file (`interaction-patterns`, `product-analyst.md`, `spec-gate`, `fix.md`, `review.md`, `authoring-standards.md`). One agent can do all of them. Steps 11 and 12 run once, after the last approved phase.

---

## Phase 1: Questions and specs

**1.1 `skills/shared/interaction-patterns/SKILL.md`: new section after § Core Rule (the single home).**

> ## Question Rounds
>
> When planning needs answers from the user:
>
> - **Look up facts, ask for decisions.** Find in the code or the docs whatever they can answer. Ask when the answer changes what gets built, what a user sees, or a business rule. When unsure whether it does, ask.
> - **When the goal itself is unclear, settle it first**: purpose, constraints and what success looks like.
> - **Then one round holds every open question that does not depend on another open question.** A question that depends on an unanswered one waits for the next round. This saves the user from answering one message at a time, and from answering something an earlier answer would have removed.
> - Put blocking decisions first. Give each question options and a recommended default. Use as many question calls as the round needs; never drop a question to fit one call.
> - **Stop after three rounds**, and write each open point that is not blocking as a stated assumption. A blocking decision is never assumed: the document stays a draft until the user answers it or delegates it.

**1.2 `skills/shared/discovery-mode/SKILL.md`.** Remove § One Question at a Time (heading and 5 bullets) and put in its place:

> ## Asking Questions
>
> Follow `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` § Question Rounds.

In § Max Iterations, remove the opening sentence, the three-row table and the closing "Do not ask a 4th round" sentence. Rename it § Assumptions and keep the `[A1]` format, which `doc-flow` cites:

> After the last question round, write the best spec you can and mark every open point that is not blocking:

**1.3 `skills/shared/discovery-mode/SKILL.md`: discovery sized to the request** (Open Decision 1). Replace "This applies to every project regardless of perceived simplicity." and the whole "Too Simple" paragraph with:

> Size the discovery to the request. A change that meets every condition of `.dev-team-agents/skills/shared/plan-mode/SKILL.md` § Plan Size for a small change needs only its compact plan, which the user still approves. Anything else, or any doubt, passes this gate, with a document as short as the subject allows.

**1.4 `agents/product-analyst.md`, edits in place (197 lines today, 200 allowed).**
- Step 4, replace the "Do not drip questions" bullet: "**Ask in rounds** per `interaction-patterns` § Question Rounds."
- Step 1, extend the Consistency line: "**Consistency**: do two rules contradict? Does one concept appear under two names/states? Does what the request says about how the system works today match the code? Raise a mismatch as a question. Check current behavior only, never design."
- Step 1, Obvious edge cases line, add to the existing list: "on a repeated request, on an external service that does not answer".
- Step 5b, extend the sentence that starts "Every spec is written `status: draft`": "Every spec is written `status: draft`; run `spec-gate` § Spec Check, then present the specs together ..." (the rest is unchanged).

**1.5 `skills/shared/spec-gate/SKILL.md`: new section before § Spec Status.**

> ## Spec Check
>
> Before asking for approval, the spec's author checks two things and fixes them in place:
>
> - **Nothing was dropped.** Go through the request and the scope overview sentence by sentence. Each requirement ends in a scenario, in Out of Scope, or in an open question.
> - **Each scenario can be tested as written.** It covers one behavior, and its `Then` names a value, message or state. If it can be read two ways, ask.

This moves a problem forward. Today an untestable scenario is caught only by § Test-First Derivation step 5, after approval and during the build.

**1.6 Pointers.**
- `skills/shared/doc-flow/SKILL.md` line 76 (Questioning row), new cell: "`.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` § Question Rounds, in the stage owner's style (`product-analyst` Step 4)". The exception about discovery-mode's pacing goes away, because the contradiction does.
- `CLAUDE-md/authoring-standards.md` § Canonical Rule Homes, one row: "Question Rounds: which questions go in one round, facts looked up and decisions asked, the three-round cap | `skills/shared/interaction-patterns/SKILL.md` § Question Rounds | Point to it; never state a pacing of their own".

**1.7 License notice for `discovery-mode`** (Open Decision 2). Add `skills/shared/discovery-mode/LICENSE` with the superpowers MIT text (Copyright (c) 2025 Jesse Vincent) and one line at the end of the skill: "Parts adapted from obra/superpowers, `skills/brainstorming` (MIT, see `LICENSE`)."

Evidence: 126 of the 618 words in our first version (commit `6bb74be`, 2026-05-04) sit in runs of six or more words shared with superpowers' `brainstorming` skill as it stood on 2026-04-30 (commit `e7a2d164`). They include the "Too Simple To Need" heading and the chat, billing, file storage and analytics example. Our repository credits it nowhere. Steps 1.2 and 1.3 remove some of that text, not all.

**Net lines, phase 1 (estimate):** about 32 added and 24 removed, plus the 21-line license file.

---

## Phase 2: Evidence that it works

**The gap today.** Test, lint and type-check results are well covered: the last writer hands over a `Checks` table, and one reviewer re-runs a row of it. Behavior is not covered as well:
- Backend, frontend and mobile agents tick a checklist before saying "done". Nothing asks them what they ran for each criterion or what they saw. The mobile list asks for a real device, which an agent usually cannot reach, so the box invites a claim it cannot back.
- `qa-specialist` reports by area (happy path, validation, errors), not by scenario. One result per scenario is required only for specs written after the fact.
- The Spec Sync Gate accepts a scenario when a test carries its ID. It does not say that the test must have run and passed.
- In `/devteam:fix`, a project without tests goes straight to the fix. Nothing asks anyone to reproduce the bug first, or to repeat the same steps afterwards.
- In `/devteam:backend`, `frontend`, `mobile` and `fullstack`, the option "apply only the QA findings" sends them to the test specialist "to adjust the tests". When QA finds wrong behavior, the code is what needs fixing, and adjusting the test would hide the bug.
- `qa-specialist` is already told to drive a real browser as a user would, but only "when validation requires" it, and nothing asks for a screenshot, a video or the console errors. Its rule also forbids a background subagent from doing it, while the QA commands always hand QA to a subagent. A QA report can therefore say "pass" for a screen nobody opened, and the user has nothing to look at.

**2.1 `skills/shared/scoped-test-execution/SKILL.md`: new section after § Checks Handoff (the single home).** Implementers, fixers, reviewers and QA already use this skill, and its "Reduced scope is not empty scope" line is the seed of this rule.

> ## Proof of Behavior
>
> Before reporting a change as working, show that it works. A project with `TESTS_REQUIRED=no` skips writing tests, never this check.
>
> - **Each scenario in `**Covers**:`, each acceptance criterion and each fixed bug has a check that ran on the finished code.** The check is a test that asserts it, or the real thing used the way a user or caller would use it: the request sent, the command run, the screen operated, the stored value read back. Compiling, lint and reading the code are not proof.
> - **A bug is reproduced before the fix**, and the same steps are repeated after it. When it cannot be reproduced, say what was tried and which evidence points to the cause.
> - **Report one line per item**, or one line for several that the same check covers: `Proof: <S<n>, criterion or bug> → <check> → <what was observed>`. The economy closing line never cuts these lines.
> - **What could not be run is `not verified`, with the reason and how to check it.** It is never reported as passed.
> - Use a local or test environment and test data, never production. Reuse a run that already covers the item; do not run it twice for the report.
>
> A proof line is the implementer's claim. `qa-specialist` runs its own check.

**2.2 Pointers in the checklists agents read before "done", one line each.**
- `agents/backend-developer.md`, `agents/mobile-developer.md` and `skills/shared/frontend-done-checklist/SKILL.md`: "- [ ] Every scenario, criterion or bug has its `Proof:` line, or is reported `not verified` (`.dev-team-agents/skills/shared/scoped-test-execution/SKILL.md` § Proof of Behavior)".
- `agents/mobile-developer.md`, the real-device line becomes: "- [ ] Checked on a **real device** when one is reachable, otherwise on a simulator; the report says which, and a missing real-device check is reported `not verified`".
- A frontend agent that cannot open a browser marks the item `not verified` and lists the screen under **Screens to check**, which the Visual Check Gate already uses.

**2.3 `agents/qa-specialist.md`: one result per scenario (174 lines today, 200 allowed).** Add after the Test Coverage Summary table of the QA Report Format:

> ### Scenarios
> | ID or criterion | Check that ran | Observed | Result |
> |---|---|---|---|
> | S1 | `POST /orders` with an empty cart | 422, "Cart is empty" | matches |
> | S2 | — | no payment sandbox here | not verified |
> | S3 | Saved a product with an empty name, in the browser | "Name is required" under the field, [screenshot](.devteam-tmp/qa/products/S3-name-required.png) | matches |

And one rule below the report template:

> **Scenarios** has one row for every scenario or acceptance criterion in scope, checked in this pass by running the feature or a test that asserts it. The implementer's `Proof:` line says where to look and is never the result. A `not verified` row goes to the Findings Table as a `QUESTION`, and the verdict is then at best PASS WITH NOTES.

The first item of the Definition of Done example becomes "Every row of Scenarios is `matches`". The `### Scope` placeholder becomes "[What was reviewed: feature/task/PR; the tree hash from `scripts/tree-state.sh` or the deployed version; the address tested]", so a result always says which code it is about.

**2.4 `skills/shared/spec-gate/SKILL.md` § Spec Sync Gate, item 1.** Replace "at least one test carries its `[spec:<feature>#S<n>]` token. A scenario with no token is reported as uncovered, not silently passed" with "at least one test carries its `[spec:<feature>#S<n>]` token and passed, in this pass or in a current `Checks` row. A scenario with no such test is reported as uncovered, not silently passed".

**2.5 `commands/fix.md`, the `TESTS_REQUIRED=no` branch.** Replace "Skip tests entirely." with: "Write no tests. The developer still reproduces the bug before editing and repeats the same steps after the fix (`scoped-test-execution` § Proof of Behavior)."

**2.6 `commands/backend.md`, `frontend.md`, `mobile.md`, `fullstack.md`: who fixes a QA finding.** Found while reading; it does not come from the external sources. The **QA** branch becomes: "**QA** → spawn the matching developer(s) to fix the behavior, plus the matching test specialist when a finding is about a missing or wrong test and `TESTS_REQUIRED` is not `no`. A test is never changed to accept the behavior QA rejected." The description of the matching quiz option changes to say the same.

**2.7 `agents/qa-specialist.md` § Browser Testing: use the screen like a user, and keep the evidence** (Open Decisions 5 and 6). Two edits. About 184 lines after 2.3 and 193 after this one, 200 allowed.

First, replace "Always run browser tests in the main/foreground agent, never delegated to a background subagent — the user must be able to watch the run live, step by step." with:

> When the user can watch the run, let them. When they cannot, because this pass was spawned in the background, run it all the same and rely on the evidence below. A browser check is never skipped for lack of an audience.

Then add, before **Mindset**:

> **Evidence**, for every scenario whose result the user sees on a screen:
>
> - **Use the screen.** Reach the page through the app's own navigation and find controls by role and visible name, label or text. An API call or a unit test does not prove what the screen shows. "X is not shown" counts only when the same check finds X where it should appear; otherwise a wrong name passes too.
> - **Save one screenshot per scenario**, at the step that shows the result, and one per failure. Open a failure's screenshot before citing it.
> - **Record a video** when one image cannot show the problem (a click that does nothing, a value lost between screens, a flicker) or when the user asks for one. Start at the steps that matter and delete a recording that did not catch the problem.
> - **Read the console and the failed requests** of each flow. A new error is a finding.
> - **Files** go in `.devteam-tmp/qa/<branch slug>/`, named by scenario and what they show. Clear only that folder when the pass starts. If git does not ignore it, use a new system temporary folder. Link each file in its Scenarios row and finding, and name the folder in the `**Verified:**` line. Say the files are temporary: they go with the worktree or the next pass.
> - **Keep secrets and people out.** Use test data and test accounts, signed in through `.dev-team-agents/skills/shared/credentials/SKILL.md` § 3b. Never capture a sign-in form, a secret or a real person's data, and never save a trace, a HAR or a session file as evidence. In production save no files unless the user asks for them in this run.

**2.8 The places this touches.**

- `skills/shared/interaction-patterns/SKILL.md` § Browser Choice. "One exception:" becomes "Two exceptions. First," and this follows it:

  > Second, a `qa-specialist` pass that keeps evidence uses the browser driver the project already has installed (Playwright, for example), because the in-app browser shows its screenshots in the conversation and does not save them to a file. With no such driver, use the order above, describe what was seen and say that no file was saved. A spawned agent cannot ask step 3's question: with no browser at all it reports the scenarios `not verified` and lists the screens under **Screens to check**. Never install a driver to get evidence.

- `skills/shared/release-qa/SKILL.md` Step 6, Verdict table row: add "· evidence file, when one was saved". Its Step 3 authorization covers actions, not recording, so production keeps no files by default.
- **Dead end found while reading; it does not come from the external sources.** When Playwright is missing, `release-qa` Step 4 and the `devteam qa auth` hint send the user to `/devteam:install`, which installs only the 11 pinned tools, and Playwright is not one of them. The table cell becomes "Stop; say that the project needs Playwright as its own development dependency, plus `npx playwright install chromium`, and offer to plan that change". The hint in `scripts/lib/devteam/qa_auth.py` says the same, and the assertion in `tests/test_qa_auth.py` that expects `/devteam:install` changes with it.
- **ADR-0054: dated amendment, no new ADR.** It already owns the first exception to the browser order and the wrong install hint:

  > ## Browser evidence amendment (date of the change)
  >
  > A `qa-specialist` pass that keeps evidence also uses the project's own browser driver, because the in-app browser cannot save an image to a file. The user loses the live view in the app's pane and gets files to open afterwards. A missing Playwright is a change to the project's dependencies, which the user decides; `/devteam:install` never covered it.
  >
  > Ideas adapted from Codeminer42/skills `user-qa` and `review-that-runs` (`b12541d`, MIT). No text or code was copied.

**What gets recorded** (Open Decision 5):

| Option | What happens | Cost and quality effect |
|---|---|---|
| **A. Screenshots always, video when it adds something (recommended)** | The wording above | One image per screen scenario, saved without the model reading it. Video only for problems that depend on time or on an earlier step, or on request |
| **B. A plus one video of the main flow** | The Video bullet also says "and one of the main flow on every pass with a screen" | A larger file and one more recorded run per pass. Easier to show to a client, but it finds nothing A misses |
| **C. Screenshots of failures only** | "one per scenario" is dropped | Cheapest. A "pass" on a screen has nothing the user can check |

**Which browser** (Open Decision 6): the wording above prefers the project's own driver when it has one (recommended). The alternative keeps the in-app browser first, so the user watches live in the desktop app but gets no files.

**What each provider has.** The rule looks at the tools present and never at the provider's name.

| Provider | Saves files | Without that |
|---|---|---|
| `claude` | The project's own driver, run from the shell | The in-app browser in the desktop app: checked, with no file. In a terminal session, `not verified` |
| `opencode`, `codex` | The same driver, when the provider allows a browser process and local network access | `not verified`, and the screen goes to **Screens to check** |

A provider's refusal to start a browser is reported as the reason, never worked around. Native mobile screens stay under the simulator rule in 2.2.

**Why not a skill, or theirs:** `user-qa` is a complete product: 356 lines of instructions, a schema of over 1,100 lines, about 900 lines of scripts, and packages installed on first run. It publishes to claude.ai, so it serves one provider, and it keeps passwords in a plain file. Its value for us is in the rules above, which fit the section QA already reads. A flow worth replaying on every change belongs in the project's end-to-end tests, which `frontend-test-specialist` already writes.

**Mirrors:** two rows in `CLAUDE-md/authoring-standards.md` § Canonical Rule Homes.
- "Proof of behavior: what counts as evidence that a change works, the `Proof:` line, `not verified` | `skills/shared/scoped-test-execution/SKILL.md` § Proof of Behavior | Point to it; never restate what counts as proof".
- "Browser evidence: screenshots, when to record video, where files go, what is never captured | `agents/qa-specialist.md` § Browser Testing | Point to it; which browser stays with § Browser Choice".

**Which source says it best:** pstack states what counts as proof (use the real thing; a check that could not run is not a pass) and repeating the reproduction after the fix. superpowers states when the rule applies (no claim of success without a fresh run). tlc is the source for tying a proof to each requirement ID. 2.1 merges the three into one rule. `user-qa` is the source for using the screen, pairing each "not shown" check and tying files to scenarios. The test for screenshot or video comes from `review-that-runs`, in the same repository.

**No new ADR:** 2.1 carries its own reasoning and extends ADR-0123's handoff without changing its table. 2.8 amends ADR-0054.

**2.7 and 2.8 can be left out** without affecting 2.1 to 2.6. If they are, also drop row S3 from the example in 2.3.

**Cost:** projects with tests mostly reuse runs they already make. Projects without tests pay for one real check per criterion, and QA writes one row per scenario. 2.7 adds about 290 words to every QA pass, with or without a screen, and browser time for each scenario on a screen. Saved images cost no model tokens unless opened.

**Net lines, phase 2 (estimate):** about 50 added, of which 7 are the ADR amendment; the rest is replaced in place.

---

## Phase 3: Sprints and tasks

**3.1 `skills/shared/backlog-template/SKILL.md` § Sprint Parallelism: two new first bullets.**

> - **Each sprint ends in something a user or client can observe**, named in its `**Goal**`. When no path through the whole system exists yet, the first sprint builds the thinnest one. Later sprints widen it, side by side where they can. A sprint that delivers only one layer says why in its Goal. This rule wins over a wider frontier. A mechanical change across many files is planned as expand, migrate in batches, contract.
> - **The Goal never hides the technical work.** Migrations, security, error handling, monitoring and required tests that the result depends on appear as tasks or acceptance criteria. Thin means fewer features, never lower quality in the ones delivered.

Reword the `**Goal**` placeholder in the sprint header: `[What a user or client can see working when this sprint ends]`. The parser does not read this field, so the format does not change.

In the "Maximize the ready frontier" bullet, change the opening to "**Then maximize the ready frontier.**"

**3.2 `skills/shared/backlog-template/SKILL.md`: new section before § Dependency Notation.** No task-size rule exists today, so nothing stops a task too large to review well or one so small that it repeats the whole review cycle for a one-line edit.

> ## Task Size
>
> A task is work that one agent delivers and one review can accept or reject on its own. It is too big when a reviewer could not check all its acceptance criteria together. Setup, configuration, docs and tests belong to the task that needs them, each with its own acceptance criterion. Small edits of the same kind are one task. Split when the agent changes, when one part must land before the other, or when a reviewer could accept one part and reject the other.

**3.3 Agent Assignment Table, same file.** "Backend tests" becomes "Backend tests for code that already exists", and the same for "Frontend tests". Tests for new code are still written: `/devteam:sprint` spawns the test author for each task when the project requires tests.

**3.4 `agents/product-analyst.md` Step 6.**
- Replace "First split the scope by independently mergeable outcome, then fill" with "First split the scope into observable results that can each be merged on their own (`backlog-template` § Sprint Parallelism) and size the tasks (§ Task Size), then fill".
- Move the bullet "every scenario of every in-scope spec is covered by at least one task" out of the gated-only list and into item 4, which becomes "**Validate the global graph and the coverage.** Every scenario of every in-scope spec is covered by at least one task. Lift every ..." (the rest is unchanged). The Covers rule already applies to every layout; only its check was limited to one.

**3.5 ADR-0061: dated amendment, no new ADR.** The rule settles a real trade-off (parallelism against an observable result) with reasoning that is not obvious from the wording, and ADR-0061 already governs these files.

> ## Observable result amendment (date of the change)
>
> Planning first splits a scope into sprints that each end in something a user or client can observe, and only then maximizes how many run at once. Splitting for parallelism alone allowed sprints that finish one layer and show nothing, so a wrong assumption could surface only when the layers met. The cost is a narrower first step: the sprint that opens the first end-to-end path runs before those that widen it. A layer-only sprint remains allowed when its Goal says why, and technical work stays visible as tasks or acceptance criteria.
>
> Ideas adapted from mattpocock/skills (`558baad`, MIT), tech-leads-club/agent-skills `tlc-spec-driven` (`5f4930b`, CC-BY-4.0, Felipe Rodrigues) and obra/superpowers (`522986d`, MIT, Jesse Vincent). No text was copied.

**Checked consumer:** `commands/site-plan.md` prescribes a foundation sprint and then a shell sprint. The "says why in its Goal" exception covers the foundation sprint, so that command does not change.

**Net lines, phase 3 (estimate):** about 21 added and 3 removed, of which 8 are the ADR amendment.

---

## Phase 4: Tests and review

**4.1 `skills/shared/spec-gate/SKILL.md` § Test-First Derivation, replace step 2.** Today it says red is expected, but never says to run the tests or to look at why they fail. A test that is red because of a typo passes that check.

> 2. Run them once and read each failure. It must fail because the behavior is missing, not because of a typo, a wrong path or broken setup. A symbol the spec or contract names and nobody has written yet counts as missing behavior. Report a test that already passes: either the behavior exists or the test proves nothing. Commit the tests red; never adjust an assertion to make it pass against a stub.

**4.2 `commands/fix.md`.**
- Phase 1a: "fails against the current (broken) code" becomes "fails against the current (broken) code with the reported symptom, not a setup error".
- Phase 1b: "until those tests (and the rest of the suite) are green" becomes "until those tests and the ones covering the touched code and its direct dependents are green". The current text contradicts `scoped-test-execution`, which allows a full run only when the user asks. This was found while reading; it does not come from the external sources.

**4.3 `skills/shared/review-result/SKILL.md` § Review Loop: new row before the Apply row.** Today `/devteam:review` says to "automatically apply every suggested change", and the loop has no outcome for a finding that is wrong. A wrong finding applied blindly can break working code.

> | **Check first** | Before applying a finding, confirm it against the current code. If it is wrong, leave the code alone and send the finding back in the re-review with the file, line or command output that contradicts it. Without such evidence, apply it. The reviewer withdraws it or answers with evidence. If they still disagree, it goes to the user as a decision (`blocked`). The final summary lists each finding that was not applied, with the reason |

**4.4 `commands/review.md` Step 9, first option:** "automatically apply every suggested change to the codebase" becomes "apply every finding that holds up (`review-result` § Review Loop)". `scripts/lib/render_provider.py` replaces this whole question block for Codex by matching its exact text, and its Codex version also says "Apply every suggested change to the codebase directly". Both copies change in the same edit; otherwise Codex keeps the old rule.

`/devteam:sprint` and `/devteam:fullstack` point to the same skill and need no edit. In an unattended run, a contested BLOCKING finding parks as `review-blocking`, as an open one does today.

**Net lines, phase 4 (estimate):** about 1 added; the rest is replaced in place.

---

## Phase 5: ADR threshold

**5.1 `skills/shared/adr/SKILL.md` § When to Write an ADR (canonical home).** Replace the four bullets, which do not say whether one is enough:

> Write an ADR when both are true:
> - The decision is hard to reverse (database engine, auth strategy, public API) **or** settles a real trade-off between workable options.
> - Its reasoning is not obvious from the result, so someone would later question it. When in doubt, it is not obvious.
>
> Affecting several components is not enough on its own. A decision below this threshold that others must follow is still written down, in the document that owns the topic (`project-context` § Memory Layers).

The existing "Skip ADRs for" line stays.

**5.2 Mirrors, reduced to one sentence each:** "Write an ADR when a decision is hard to reverse or settles a real trade-off, and its reasoning is not obvious from the result."

| File | Change |
|---|---|
| `CLAUDE.md` § ADR Trigger Rule | Three bullets become the sentence plus a pointer to the `adr` skill |
| `commands/learn.md` line 43 | "Decision is hard to reverse or settles a real trade-off, and its reasoning is not obvious" |
| `scripts/hooks/stop/03e-adr-gap-check.sh` lines 104 to 111 | Same condition in the message; detection logic unchanged |
| `skills/shared/project-context/SKILL.md` line 103 | "Is it a hard-to-reverse or trade-off choice with non-obvious reasoning?" |
| `skills/shared/project-context/SKILL.md` line 94, `README.md` and `README.pt-BR.md` (Decisional row) | "Why a hard-to-reverse or trade-off choice was made", with the same meaning in Portuguese |

**5.3 Lines that contradict the threshold.** `agents/software-architect.md` lines 8 and 89 and `skills/architecture/architecture-docs/SKILL.md` line 52 ask for an ADR on "every significant decision". They become "every decision that meets the `adr` skill's threshold". The decisions themselves stay in the architecture documents, which those lines already require.

**No ADR for this change:** its reasoning is stated in the rule itself, and rewording it back is easy.

**Net lines, phase 5 (estimate):** about 7 added and 8 removed.

---

## Phase 6: Simplest solution first

**What exists today.** We already adapted ponytail on 2026-12-15 (commit `8eb436b`, ADR-0114). `skills/shared/reuse-guidelines/references/smallest-complete-change.md` holds an ordered check to run before writing code. It ships switched off on every provider until our own benchmark is approved, and one line in a project's `CLAUDE.md` or `AGENTS.md` switches it on.

With the ladder off, the coding agents still get two things before they write: the reuse registry (backend and frontend also read the existing code of the area) and a short KISS/YAGNI/DRY principle. What they do not get is the order to check (standard library, platform, installed dependency) or the bug-fix rule (find every caller, fix the cause once). The reviewers look for excess afterwards. Those fragments are a line or two each, so merging them would save almost nothing.

**6.1 Fix the ladder's text.** It has these gaps against ponytail's current version, our own rules and the user's quality limit:
- New opening line for § The Ladder: "The goal is the simplest solution that fully meets the requirements, including the error handling and edge cases that the requirements or the project's standards call for. When fewer lines and correct behavior conflict, correct behavior wins."
- New first rung in item 2: "nothing: leave out what nobody asked for, and say so in one line".
- Standard library rung: "the language's standard library or the platform, unless the project has its own version".
- One-line rung: "a one-line expression a reader understands at a glance".
- § Never Cut becomes:

> The ladder shrinks new code, never these:
>
> - acceptance criteria, spec scenarios and anything the user asked for
> - the edge cases that the requirements or the project's standards call for
> - security checks: input validation at trust boundaries, authorization, secret handling
> - error handling at external boundaries, and any that prevents data loss
> - accessibility
> - the project's architecture, layers and code standards
> - the tests the project's test gate requires, and the tests that cover the fixed bug
> - review checklists and reuse-registry rules

`tests/test_change_ladder_default.py` pins phrases of this file ("acceptance criteria", "test gate", "reuse-registry rules" and others); the wording above keeps them. The row in `CLAUDE-md/authoring-standards.md` that summarizes the ladder gets the new first rung.

**6.2 When it applies** (Open Decision 3). The recommended option changes no shipped default:

| Option | What happens | Cost and quality effect |
|---|---|---|
| **A. Trial, then decide (recommended)** | The user picks one project and adds the existing switch line there. The default for everyone waits for our benchmark, as ADR-0114 says | About 350 words read by each coding agent, in that project only. Any quality loss stays in one project |
| **B. On by default now** | A dated ADR-0114 amendment, a pointer in the five coding and test agents, and a rewrite of the test that keeps it off | The same words in every coding agent run, in every project. Behavior changes before we have measured its effect on quality |
| **C. Leave it off** | Only 6.1 lands | None |

**Net lines, phase 6 (estimate):** about 6 added; the rest is replaced in place.

---

## Phase 7: Usage limits and delegation

**The gap today.**
- Finished steps already survive a cut in a sprint or an autopilot run, because both commit as they go and resume at the first unfinished step. Outside those modes, a cut agent leaves its changed files in the worktree, but nothing records how far it got.
- No rule says that a usage limit is different from a silent agent. § Spawn Integrity check 5 nudges a silent agent twice, so it can spend both attempts against a limit that only time removes.
- Nothing looks at the remaining usage before a long run. The autopilot budget counts hours, and its environment checks do not mention usage.
- The spawning rules say when agents run in parallel, but not when several steps belong to one agent. Every agent loads its context again: about 56,000 tokens in its first request, the median in our own token-cost plan.
- `token-efficiency` promises savings ("~50%", "70–80%", "90–95% on average") that come with no measurement.

**7.1 A usage limit is a pause.** In `skills/architecture/orchestration/SKILL.md` § Spawn Integrity, check 5, new bullet after "Cap it" (471 lines today, 500 allowed):

> - **A usage or rate limit is not a stall.** When an agent or the provider reports one, do not nudge, retry or spawn on that provider before the reset. Leave the worktree as it is. As soon as the session can act, record the finished steps, the step that was cut and the files it changed, where the run already keeps its state (the autopilot run, the sprint file, otherwise the session summary). Tell the user what stopped and the reset time, when the provider gave one. After the reset, give the cut step to a fresh agent with that record, and have it read the diff before editing. Changing provider or lowering the tier to get around a limit is the user's choice.

In `skills/shared/autopilot/SKILL.md`, the table that lists "Blocked tool or sandbox refusal", new row after it:

> | Usage or rate limit | Orchestration § Spawn Integrity check 5. Park the step; when nothing else can run before the reset, end the run with `blocked` | `blocked-tool` |

This works only once the session can act again. When the limit stops the main session too, nothing can be written at that moment, and what survives is what was saved before it. Larger item L2 is the one that closes that hole.

**7.2 Look at the remaining usage before a long run** (Open Decision 7).
- `skills/shared/autopilot/SKILL.md` § Pre-flight, Environment checks, new row:

  > | Every provider | How much of the plan's usage is left, when a tool in this session reports it | Say the percentage used and the reset time. From 80% used, ask: wait for the reset, run fewer steps, or go on. When nothing reports it, say so and name the provider's own usage screen. Never estimate it |

- `skills/shared/sprint-orchestration/SKILL.md` § 3, after "token use multiplies with the count.": "Add the remaining usage when a tool in this session reports it, or say that it could not be read." It is information, not a question: naming the sprints is still the consent to start them.

The 80% comes from alethe and is a starting point, not a measured value. The alternatives for Open Decision 7 are to state the number and never ask, or to leave 7.2 out and keep only 7.1.

| Provider | What exists today | Read by this step |
|---|---|---|
| `claude`, desktop app | A session tool that returns the 5-hour and weekly percentage with the reset time | Yes |
| `claude`, terminal | The status line receives `rate_limits` on Pro, Max and Ultra plans, after the first reply. The agent itself does not see it | No. The user checks the usage screen |
| `codex` | The session files on disk hold `rate_limits` with a percentage and a reset time (seen in 29 of the 30 newest files on this machine) | No. Reading them needs code (L1) |
| `opencode` | No source found | No |

**7.3 `skills/architecture/orchestration/SKILL.md` § Orchestration Flow, item 3: two bullets.**

> - One agent per independent piece of work, not one per step: consecutive steps for the same agent on the same files go in one spawn. A sprint task keeps its own spawn, and a reviewer is never the author.
> - Ask a research agent for its findings with `file:line`, not for an account of the search.

**7.4 `skills/shared/token-efficiency/SKILL.md`: remove the numbers nobody measured.** Delete the line "Savings: ~50% token cost ...", the sentence "Saves 70–80% tokens ..." and the whole § Cost Impact. Rule 12 becomes: "Spawn an Explore subagent when the answer means reading many files. When two or three files answer the question, read them yourself."

**What does not change, and why:**
- **Model tiers.** Each agent already has a tier, and the repetitive work already runs on the cheapest one. alethe itself says that cheap models must never judge correctness. Moving more work down would trade quality for cost, which the user ruled out. `/devteam:insights` already suggests tier changes from real runs.
- **Cost during and after a run.** `devteam tasks trace`, `devteam insights report` and the app's project cost metrics (ADR-0088) already show it as estimates at list price.
- **Reading load.** alethe prints only the part of a playbook that a run needs. That supports splitting `interaction-patterns`, which stays a separate piece of work.

**Rejected:** its runner and its workers from other providers, playbooks and profiles, budgets in dollars, scoring of briefs, several agents competing on the same task, and the mode that runs a hook on every prompt and after every tool call.

**No ADR:** these are working rules that are easy to reword.

**Cost and quality effect:** about 150 words more for whoever coordinates agents, and one check before a long run. 7.3 may save one agent start each time it joins steps. No saving is promised, because it was not measured. No check or review is removed.

**Net lines, phase 7 (estimate):** about 14 added and 12 removed.

### Larger items (not in any phase)

These need new CLI, hook or app code, so each one would get its own plan (Open Decision 8).

| # | Item | What it solves | Size | Recommendation |
|---|---|---|---|---|
| L1 | **Read the remaining usage by command**, per provider, for the pre-flight and the app | 7.2 can read it only in the Claude desktop app | Medium: one module, one JSON contract, tests per provider. `claude` in the terminal also needs a status line script that saves the reading, and `opencode` would report "unavailable" | Later, if runs keep hitting limits by surprise |
| L2 | **Autopilot records a usage limit by itself and can continue after the reset** | A limit that stops the main session leaves no reason in the run, and nothing continues it | Medium: a new end reason, the hook side per provider (`claude` documents a `StopFailure` event with a `rate_limit` type; the other two need checking), tests | First of the three, once a run is actually lost this way |
| L3 | **Estimated cost before a run**, from past runs of the same kind | Before a run we only say that token use multiplies | Medium: uses the data ADR-0088 already stores, and must say when there are too few runs to estimate | Later |

---

## Phase 8: The point first, details after

**The gap today.** The rules for direct replies already exist and reach every provider: answer first, one sentence per fact, no preamble, no recap (`plain-language`, ADR-0115). Our own test measured 14% fewer output tokens per task, with no fewer defects found. What still makes replies heavy is the formats we require:
- `plan-mode` asks for the full checklist of every step, with times, after every step. A plan with eight steps prints all eight lines seven times, while the native task list shows the same thing.
- The closing message puts "Needs you" eighth of nine, after the delivery, the checks, the risks and what was left out.
- Its caps ("Up to 5", "Up to 3") do not say what happens to the rest, so a fourth risk can vanish without a word.
- `/devteam:review` prints every finding and then offers "Skip, just show the summary", described as "print the full review report", which would print them again. Two lines later it asks for a one-line confirmation instead.

**8.1 `skills/shared/plain-language/SKILL.md` § Output Budget: two bullets.** Agents reach this file through a pointer in `project-context`, and not every session follows it. Most of the effect therefore comes from 8.2 and 8.3, which change formats already in use.

> - **Details later, never hidden.** After the result and what the reader must do, leave out detail that changes neither, and say in one line where it is: a file, the diff, or "ask for X". In a long list show the five items that matter most, then the total and where the rest is. A list the reader asked for, or must act on item by item, stays complete. So does a sub-agent's report, because its caller cannot ask for more.
> - **Never left for later:** a failure, a risk, a caveat that changes a decision, anything unverified, a pending question. State a cause only when the evidence shows it; otherwise say it is not known yet.

The last sentence comes from the source's own test: its rule "cause, then fix" made the model state causes it had no evidence for.

**8.2 `skills/shared/output-format/references/closing-message.md`** (Open Decision 9).
- "Needs you" moves from row 8 to row 4, right after "Where it is". The other rows keep their order. The full example moves the section to match.
- New rule in "Rules that apply across sections": "A limit cuts lines, never facts. When items are left out, the last line says how many and where they are. For Risks and Out of scope, that line names each one."
- `scripts/hooks/user-prompt-submit/07-closing-format.sh`: the three label strings (`en`, `pt-BR`, `es`) put "Needs you" first, before "Delivered". The line keeps its length.
- `tests/test_closing_message.py`: the `SECTIONS` list follows the new order. The test already covers every provider.
- ADR-0128 does not change. It leaves the section order to the reference file.

**8.3 `skills/shared/plan-mode/SKILL.md` § Progress Reporting** (Open Decision 9). The per-step format becomes:

> ```
> ✅ Step {step_number}/{step_total} done: {step title}. {what came out of it, in one sentence} ({time spent})
> Next: {next step title}
> ```

The rule about the checklist becomes:

> - The native task list (§ Task List Mirroring) shows every step. Print the full checklist, with `[x]` and the time of each finished step, only when the provider has no such list or the user asks for it.
> - Anything in the step that failed, was skipped or was not verified gets its own line, in that same message.

One message per finished step, the measured time and the total time in the closing message all stay. The same two lines work in the three providers. Codex ships with its task list tool off, so there the checklist still appears until the user turns the tool on.

**8.4 `commands/review.md` Step 9, third option:** "**Skip, just show the summary** — do not modify any files; print the full review report" becomes "**Skip** — do not modify any files". The findings are already on screen from Step 8. `scripts/lib/render_provider.py` holds a copy of this block for Codex and changes with it (see 4.4).

**The choice in Open Decision 9:** change the closing order and the step update (recommended), change only one of them, or keep both and land 8.1 and 8.4 alone.

**Checked and left alone:**
- `/devteam:sprint` lists the agents' assumptions after each round and again at the end. The first lets the user correct one early, and the second is the full record. Cutting either could lose a fact.
- The `work-feedback` table appears only when the user turned it on.
- Review findings, plans, open decisions and the morning report keep their full formats. They are what the user decides from.

**Rejected from the source:** its always-on hook (our per-prompt line and the instruction block already do this), a time estimate in every step (we do not invent estimates), the next action always on the first line (the result comes first, and what the user must do comes right after), repeating the state in every reply, and a new skill for it.

**No change to the instruction block** installed in projects. A new line there costs tokens on every turn and needs a marker upgrade in every project.

**Cost and quality effect:** shorter step updates and closings, with about 130 words more in `plain-language`, which is read only when loaded. The main risk is a detail cut too far, which the "never left for later" bullet and the new limit rule guard against. No fact that a reply gives today is dropped without a pointer.

**Net lines, phase 8 (estimate):** about 6 added and 6 removed.

---

## Phase 9: Visual identity and generic output

Source of the question: `nutlope/hallmark` (MIT), commit `04977e15f3dfd6ee4b74c887dac3eb52665d6c92`, 2026-11-11. Approvable on its own. Line numbers are those of `f181eba`.

**In one line:** bring no new skill; make the one skill every UI writer already loads say what decides the look, make reviewers able to check it, and fix a broken load list.

**Providers:** all of `ALL_PROVIDERS` (`claude`, `opencode`, `codex`). Canonical files only; no provider-specific wording.

**Out of scope:** vendoring or installing hallmark; a linter, hook, theme catalog, rotation log or script; a new agent, command or skill; any change to `skills/third-party/`.

### What is wrong today

| # | Gap | Evidence |
|---|---|---|
| G1 | Our design skills give opposite taste advice, and the oldest text wins | `skills/design/third-party-design-skills/SKILL.md` line 11: the framework's own design skills win over a third-party one. `skills/design/frontend-design/SKILL.md` lines 29 to 39 ask for gradient meshes, grain, dramatic shadows, custom cursors, surprising scroll effects, and never system fonts. `skills/third-party/impeccable/reference/craft-floor.md` § Refuse and `emil-design-eng/SKILL.md` § 1 say the opposite on several of these; `impeccable/reference/operate.md` and iOS HIG allow system or single families |
| G2 | The same skill tells an agent to vary and invent, even inside an existing product | `frontend-design` line 37 ("No design should be the same") against `agents/frontend-developer.md` § Design System ("New UI matches the project's existing visual language") and `commands/prototype.md` line 49 ("Never redesign what it copies"). It names no exemption for existing systems, references or dashboards |
| G3 | Identity is never derived from the client by rule | `frontend-design` asks for purpose and tone and a "BOLD" extreme, not for the client's material. `layout-flow-proposals` § Directions requires directions to differ from each other, not from what any competitor would get |
| G4 | No reviewer checks for it | `agents/frontend-reviewer.md` §§ 1 to 13 have no visual-identity category; `agents/ui-ux-designer.md` § Consultive output has none either. The third-party routing may add a critique, optionally |
| G5 | A chosen direction does not reach later feature work | `docs-sync` § `design-system` schema (lines 122 to 128) holds values and components only. `brand-guide` is read by no builder agent; `/devteam:frontend` and `/devteam:design` do not pass it |
| G6 | `/devteam:relayout` lists quality skills at paths that do not exist | `commands/relayout.md` line 35: seven of the eight `skills/shared/...` entries live under `skills/design/` or `skills/architecture/`. Found while reading; not from hallmark |

**Where the rule reaches the writer today** (the load is a written instruction, not enforced):

| Command | Writer | Identity text it gets |
|---|---|---|
| `layout` | `ui-ux-designer` | `frontend-design` (agent's four fixed loads), plus `layout-flow-proposals`; `ui-ux-pro-max` or `impeccable` only if the routing picks one |
| `prototype` | `frontend-developer` | `frontend-design` through the agent's "Creating or changing any UI" trigger; the command calls `site-prototype` the design guidance for the run, and that skill has no identity rule |
| `design` | `ui-ux-designer` | same four loads; reads `design-system.md`, no direction field |
| `frontend` | `frontend-developer` | `frontend-design`; no `brand-guide`; review is `code-reviewer` routed to `frontend-reviewer` categories, none on identity |

### 9.1 Rewrite `skills/design/frontend-design/SKILL.md` (the single home; Open Decision 10)

Keep the frontmatter and `LICENSE`. Replace the body:

> # Frontend Design
>
> Adapted from Anthropic's `frontend-design` skill (Apache-2.0, see `LICENSE`); changed by this project.
>
> ## What Decides the Look
>
> A higher source is followed as written; taste fills only what it leaves open.
>
> 1. The user's words, and a visual reference the task says to match.
> 2. The project's design system, brand guide, approved layout direction and platform guidelines (iOS, Android).
> 3. The existing UI of the product.
> 4. The client's subject, content and audience.
> 5. General taste: this skill and any third-party design skill. When they disagree, this skill wins.
>
> ## When to Invent
>
> Invent a direction only for a new surface that sources 1 to 3 leave open. Otherwise match what is there: no new font, color, radius, shadow or motion style. Report a gap instead of filling it.
>
> On screens people work in (dashboards, admin, settings, forms, tools), familiarity comes first: standard controls and layouts, one family or the system font when it serves, identity carried by tokens and detail.
>
> ## Finding the Identity
>
> Before code, write one line each: the subject, the audience, the page's one job, and the real material (photos, figures, names, the words the client uses).
>
> Then state the direction: palette, type, layout and the one thing a visitor should remember. Each choice names the client fact it comes from.
>
> **Competitor test:** when the direction or a headline would work unchanged for a competitor, rework it. When the input is too thin to pass, say what is missing; never invent a fact.
>
> ## Default Habits
>
> These usually mean nothing was decided. Keep one only when sources 1 to 4 call for it:
>
> - warm cream with a serif and a clay accent; near-black with one neon accent; purple-to-blue gradient; hairline newspaper columns
> - a centred hero over three equal icon cards; a big number with a small label; a small label above every heading; one word of a headline in another color
> - the same entrance on every section; a typeface picked by habit (Inter, Roboto, Space Grotesk)
>
> Swapping a habit for its opposite decides nothing either. A list of banned looks is not a direction.
>
> ## Craft on a New Surface
>
> Commit to one clear direction, bold or quiet. Pair a characterful display face with a readable body face. Let one color lead and accents be sharp, all as CSS variables. Compose with intent: asymmetry, scale, space or density when the content asks. Add depth or texture when the direction calls for it. Prefer one well-made moment of motion to many small ones. Match the code's effort to the direction.
>
> Never traded for looks: contrast, visible focus, reduced motion, touch targets, performance budget, real copy.
>
> ## Before Done
>
> For a new or restyled surface: look at it rendered at phone and desktop widths when the runtime can, otherwise report `not rendered`. Run the competitor test on the page and fix what fails.

Net: about +25 lines (41 today, about 66).

### 9.2 Grounded directions

`skills/design/layout-flow-proposals/SKILL.md` § Directions, new row after **Distinct**:

> | Grounded | Each thesis names the client fact its direction grows from (`frontend-design` § Finding the Identity); a direction that would fit a competitor unchanged is reworked |

§ Fidelity Check, extend the "The directions differ" item with: "; each passes the competitor test". The `thesis` field and its 240-character limit do not change. Net: +1.

### 9.3 The direction survives into feature work (Open Decision 12)

- `skills/shared/docs-sync/SKILL.md` § `design-system`, schema line becomes `## UI Library / Color Tokens / Typography Scale / Component Inventory / Spacing Scale / Visual Direction`, plus: "**Visual Direction** (optional, at most 5 lines): what the product should feel like and why, its one memorable element, and what it avoids. Written from an approved layout direction or a brand guide; never invented to fill the section." The 80-line cap stays.
- `skills/design/design-system-audit/SKILL.md` line 105, add `/ Visual Direction` to the schema it restates.
- `skills/design/brand-design-system/SKILL.md` § Workflow step 3, append: "and `## Visual Direction` in `design-system` from the guide's personality and mood".

Builders already read `design-system.md`, so no agent changes. Net: about +2.

### 9.4 A reviewer can check it, with evidence (Open Decision 11)

`agents/frontend-reviewer.md` § 8, one bullet (199 lines today, 200 allowed):

> - **Identity** (new or restyled UI only; load `.dev-team-agents/skills/design/frontend-design/SKILL.md`): a departure from the design system or approved direction, or a § Default Habits item no source calls for. Name the file and line or the screenshot; without that evidence, do not report it. A default habit is at most `[SUGGESTION]`

`/devteam:frontend` reaches it because `code-reviewer` applies these categories for a frontend diff. Departures from the design system keep the severity they already have. `ui-ux-designer` already loads the skill; its report's Consistency line covers it, so it is not edited.

`skills/shared/frontend-done-checklist/SKILL.md`, after line 10:

> - [ ] New or restyled surface: passed `frontend-design` § Before Done

Net: +2.

### 9.5 Third-party taste

`skills/design/third-party-design-skills/SKILL.md`, after the routing table:

> `ui-ux-pro-max` matches by product category, which tends to give every product in a category the same look: treat its matches as candidates and test them against the client's facts (`frontend-design` § Finding the Identity).

Net: +2.

### 9.6 Fix the relayout load list

`commands/relayout.md` line 35 becomes:

> - **Quality skills to apply before declaring done** (under `.dev-team-agents/skills/`): `design/frontend-design`, `design/design-system-audit`, `design/mobile-design`, `architecture/frontend-code-quality`, `architecture/component-patterns`, `architecture/css-quality`, `architecture/accessibility-patterns`, `shared/frontend-done-checklist`.

Net: 0.

### 9.7 One copy of `frontend-design` (Open Decision 13)

The wording below was written after the choice was made; the user has not read it yet.

- `skills/shared/setup-scan/SKILL.md` § Skill Availability Checks: delete the `frontend-design` row, because the skill ships with us. The line under the table becomes: "`frontend-developer` and `ui-ux-designer` depend on it. `frontend-design` ships with dev-team-agents: never ask the user to install it."
- `skills/design/design-system-audit/SKILL.md`: the heading "`anthropic-skills:frontend-design` Integration" becomes "`frontend-design` Integration", and its text becomes: "Load `.dev-team-agents/skills/design/frontend-design/SKILL.md` at the start of every design session. It decides what the look is based on and when to invent; this skill owns the tokens and the components."

To check during execution: `web-design-guidelines` also exists under `skills/design/`, so its install row may be redundant too. Report it; do not change it in this phase.

### Mirrors

- `CLAUDE-md/authoring-standards.md` § Canonical Rule Homes, one row: "Visual taste: what decides the look, when to invent, the competitor test, default habits | `skills/design/frontend-design/SKILL.md` | Point to it; never restate a list of banned looks".
- `CHANGELOG.md` `[Unreleased]` § Changed.
- Regenerate `.opencode/agents/` with the repository's own step (9.4 changes an agent). Never edit it by hand.
- `README.md` / `README.pt-BR.md`: a grep of `README.md` finds no `frontend-design` mention, so no change expected.

**Total net, estimate:** about +33 lines. Context cost: about 25 more lines in every UI writer run, plus the same file in a frontend review of new UI.

### Safeguards: what each removed or loosened rule protected

| Removed from `frontend-design` | What it protected | Where it stays |
|---|---|---|
| "No design should be the same", vary themes and fonts across runs | Output not converging | Client facts, the competitor test, and layout's 2 to 4 distinct directions. An agent keeps no memory between runs, so the old line could not be followed. **Real loosening:** two similar clients may now get similar pages |
| "NEVER ... system fonts, Arial, Inter" | Unchosen typography | Default Habits; system fonts allowed only where a platform or a working screen calls for them |
| Custom cursors, surprising scroll and hover effects, the list of background effects | Ambition | Craft keeps depth, texture and one moment of motion; cursors and scroll tricks remain possible when source 1 or 2 asks |
| "Don't hold back ..." and the long direction menu (brutalist, retro, organic ...) | Boldness, range | "Commit to one clear direction, bold or quiet". Some range may be lost; the menu was also a shortlist every run drew from |
| "Production-grade and functional" code | Working output, not a mock | `frontend-developer`, its done checklist and reviewers, which already require it |
| Nothing from accessibility | | Now stated in the skill, which it was not before |

### How a regression would be noticed, and what cannot be measured

| Signal | Shows |
|---|---|
| Lints and tests below | Files are sound. Nothing about taste |
| Same client folder through `/devteam:layout` before and after, for two clients; one dashboard task through `/devteam:frontend`; the user compares without knowing which is which | Whether directions got more specific, blander, or the dashboard drifted from its system. The only real test, and it costs full runs |
| Identity findings in `frontend-reviewer` reports, read by hand | Noise (findings without evidence, or applied against a reference) or silence |

**Cannot be measured:** whether a page "looks generated". No benchmark of ours grades it, and hallmark's own evidence does not either (its linter scores its own list). Keep this phase in its own commit so it can be reverted alone.

### Checks

| Check | Command |
|---|---|
| Authoring rules, sizes, orphans | `bash helpers/agent-lint.sh`, `bash helpers/size-limits.sh`, `bash helpers/orphan-skill-scan.sh` |
| Retired claims | `python3 helpers/canonical-facts.py` |
| Old wording gone | `grep -rn "No design should be the same" skills` and `grep -rnE "skills/shared/(frontend-design\|design-system-audit\|component-patterns\|css-quality\|accessibility-patterns\|mobile-design\|frontend-code-quality)" agents commands skills` find nothing |
| Tests | `tests/test_third_party_skills.py`, `tests/test_static_site_commands_render.py`, `tests/test_layout_preview_gate.py`, `tests/test_planning_routing.py`, `tests/test_checks_handoff.py`, `tests/test_shipped_path_budget.py` |

None was run while drafting.

### Attribution

- Hallmark (MIT, "Hallmark contributors", Together AI): ideas only, in our own words (competitor test, defaults as habits, existing design off limits, working screens follow familiarity, narrow evidence for review). No text, theme, image or script copied.
- `frontend-design` stays Apache-2.0 with a change notice.

### Risks

- The habit list becomes a new uniform look (avoid all of it the same way). Mitigation: it is "keep only when a source calls for it", with the opposite-swap warning; no rule prescribes a replacement.
- The reviewer invents taste findings. Mitigation: evidence required, `SUGGESTION` cap, new or restyled UI only.
- `frontend-reviewer.md` reaches its 200-line limit. The next addition there needs a removal.
- The planning-improvements plan also edits `frontend-done-checklist` and `authoring-standards.md`; added lines only, no overlap in wording.
- Claude Code users may also have Anthropic's own `frontend-design` plugin, which `setup-scan` line 37 asks them to install: a second text under the same name (Open Decision 13).

### Scoped review
Per `CLAUDE.md`: `code-reviewer` and `software-architect` in parallel, with the safeguards table. No `scripts/`, hook or installer is touched.

---

## Optional quality additions

These improve quality at a real cost, so the user chooses (Open Decision 4). **Picked: Q1 and Q2.** The others stay here for reference and are not part of the plan.

| # | Addition | Gap today | Cost | Recommendation |
|---|---|---|---|---|
| Q1 | **Review the whole sprint before it closes.** One `code-reviewer` pass over the full sprint diff when the sprint has two or more tasks. Home: `commands/sprint.md` Step 6 | Each task is reviewed on its own commits, and no later step requires a look at how the tasks fit together. `/devteam:pr` reviews only when asked | One review per sprint, about 3 lines of text | Yes |
| Q2 | **Neutral review prompts.** One row in `review-result` § Review Loop: the prompt gives the scope and the requirements, never the expected verdict or a finding to leave out | No rule covers it. No failure has been seen | 1 line of text, no extra run | Yes |
| Q3 | **QA on bug fixes in projects without tests.** `/devteam:fix` always spawns `qa-specialist` to repeat the original steps | After phase 2 the developer shows the proof, but nobody else repeats it unless the user picks a QA pass | One extra agent per fix | Only for projects where a failed fix is expensive |
| Q4 | **A written way to check each main feature, per project**: where it is, which role and test data it needs, and what proves it works. Home: a page in the project's own docs, read by QA | Starting the app is recorded in the environment catalog, and signing in in the `login` fields of `credentials.local.json`. No document says how to exercise each feature, so every QA pass works it out again | One document per project that goes stale unless someone maintains it | Later, if `not verified` rows keep appearing for the same reason |
| Q5 | **A fresh reader for specs.** An agent that did not write the specs lists what it would have to guess to build them | The author checks its own spec (1.5). Specs that touch several layers already get an architect for the contract | One extra agent per planned scope, about 4 lines | Only if 1.5 proves too weak |
| Q6 | **Break the code to prove the test.** For money, permissions and data deletion, change the code briefly and confirm the test fails | Red-first (4.1) already proves this for work with a spec. Tests written afterwards have no such proof | One more test run per critical rule, about 3 lines | Only for projects with that kind of risk |
| Q7 | **Run the ladder benchmark** (arm 2 of `docs/development/plan-agent-token-cost.md`) | The effect of the ladder with our agents is unmeasured | That plan estimates $150 to $250 for three providers | After the trial in 6.2 |

Wording for Q1, if picked: "A sprint with two or more tasks gets one `code-reviewer` pass over its full diff before the summary, looking at how the tasks fit together. Findings follow § Review Loop."

Wording for Q2, a new row after **Round** in `review-result` § Review Loop (written after the choice was made; the user has not read it yet):

> | **Prompt** | A review prompt gives the scope, the requirements and the checks already run. It never states the expected verdict, plays down a risk or names a finding to leave out |

---

## Quality safeguards

**Where each removed or loosened protection goes:**

| Step | What the old text protected | Where it stays |
|---|---|---|
| 1.2, one question per message | The user is not flooded; later questions build on earlier answers | Unclear goals are settled first, dependent questions wait, blocking ones come first |
| 1.2, no fourth round | The conversation ends | The three-round limit stays for points that are not blocking. A blocking one can no longer turn into an assumption, which is stricter than today |
| 1.3, the gate for every change | Small requests with hidden assumptions | The small-change conditions are strict: one file, no design choice, no contract change. The user still approves the plan, and any doubt goes to the full gate. **A real loosening** (the other is in 9.1), so it is Open Decision 1 |
| 2.2, "tested on a real device" | A real device is tried before release | Still preferred. When it did not happen, the report now says so, where today the box could be ticked without it |
| 2.5, "skip tests entirely" | No tests are forced on a project that does not want them | Still true. Only the check is required |
| 2.6, QA findings to the test specialist | Test gaps found by QA get fixed | The test specialist is still spawned for those |
| 2.7, browser runs only where the user can watch | The user sees what QA does | Still preferred. When nobody can watch, saved files replace the live view, where today the check could be skipped |
| 2.8, in-app browser first for QA | The user watches in the app's pane, with no question asked | Unchanged for the Visual Check Gate and for projects without a driver of their own. QA names the browser it used |
| 3.1, widest parallelism first | Speed | Still applied, after the observable result. Some scopes will take longer |
| 3.3, separate test tasks | Tests are visible in the plan | Tests become an acceptance criterion of the code task, and the sprint still spawns the test author |
| 4.2, the rest of the suite | Regressions far from the fix | Tests of the touched code and its dependents, then CI. A project without CI is told that the full suite did not run |
| 4.4, apply every finding | No finding is ignored | Skipping one needs evidence, the reviewer answers, and the summary lists it |
| 5.1, "affects multiple components" | Shared decisions get recorded | They go to the document that owns the topic. When the reasoning is in doubt, the ADR is written |
| 6.1 | Nothing is removed; the never-cut list grows | |
| 7.3, one agent per step | A fresh context for each step | Kept for sprint tasks, reviewers and independent work. Joined steps are those the same agent would do on the same files |
| 8.2, "Needs you" near the end | It sits next to the final question | The final question still closes the message and repeats the result |
| 8.3, the checklist after every step | The user sees the whole plan's progress | The native task list. Without one, the checklist is still printed |
| 8.4, "print the full review report" | A user who skips can read the findings | They were shown in Step 8 of the same command, before the question |

**How we would notice a regression:**

| Signal | Tool we already have | What it shows |
|---|---|---|
| Broken references, size or structure | The lints and scoped tests in step 11 | The files are still sound. It says nothing about how agents behave |
| Missed defects in fixes, tests and reviews | `helpers/token-bench`: eight tasks (three reviews, an architect check, a backend fix, a frontend change, QA and test writing) with seeded defects, hidden checks and a completeness grade | Quality of code and review before and after. Costs money: our earlier plan estimated $65 to $95 per arm. Worth it for phases 2, 4 and 6 |
| More findings per review, or more reviews that find nothing | `/devteam:insights` | A trend over real use. It needs weeks of data and does not say which rule caused the change |
| `not verified` rows, `Proof:` lines that QA contradicts, and screen scenarios marked `matches` with no file and no reason | Agent and QA reports, once phase 2 lands. Read by hand | Whether agents claim more than they checked |
| The user asks for something a reply should have said | Read by hand, once phase 8 lands | Whether replies got too short |
| Requirements found missing during the build | Spec amendment logs and open decisions raised in sprints. Read by hand | Whether specs got better or worse |

**What cannot be measured today:** the quality of plans, questions, specs and sprint splits. No benchmark task covers planning. The check is to run `/devteam:plan` on one real feature after phases 1 and 3, compare it with an earlier plan, and let the user judge. If a phase makes things worse, revert it alone; land each phase as its own commit so that is possible.

---

## Step 11: Changelog, generated files, verification
- `CHANGELOG.md` `[Unreleased]` § Changed: one entry per approved phase, naming its sources with URL, commit and license.
- `.opencode/agents/` is generated output that this repository tracks. Regenerate it with the repository's own install or sync step after `agents/` changes; never edit it by hand.
- `README.md` and `README.pt-BR.md`: phase 5 changes the Decisional row. For 2.7, the `/devteam:qa` row and the `qa-specialist` row say that screens are checked in a browser with screenshots, and video when needed. For the rest of phase 2, check whether they describe the QA report or `/devteam:fix`, and update both files if they do.
- `helpers/canonical-facts.json`: no new entry is planned.

| Check | Command |
|---|---|
| Authoring rules | `bash helpers/agent-lint.sh` |
| Size limits | `bash helpers/size-limits.sh` |
| Orphan skills | `bash helpers/orphan-skill-scan.sh` |
| Retired claims | `python3 helpers/canonical-facts.py` |
| Leftover wording | `grep -rnE "One Question at a Time\|Do not drip\|one-question-per-message\|[Ee]very significant decision\|Skip tests entirely" agents skills commands templates` finds nothing for the approved phases |
| Phase 1 tests | `tests/test_documented_answer_first.py`, `tests/test_planning_routing.py`, `tests/test_layout_preview_gate.py`, `tests/test_spec_gate.py`, `tests/test_plan_mode_size.py`, `tests/test_shipped_path_budget.py` |
| Phase 2 tests | `tests/test_checks_handoff.py`, `tests/test_spec_gate.py`, `tests/test_planning_routing.py`, `tests/test_review_board.py`, and for 2.8 `tests/test_qa_auth.py`, `tests/test_layout_preview_gate.py` |
| Phase 2, real use | Run `/devteam:qa` on a small local app with one planted screen bug, on each of `claude`, `opencode` and `codex`, once with Playwright in the project and once without. With it: the bug is found, each file opens, `git status` stays clean and no file holds a secret. Without it: no invented evidence, and `not verified` where no browser could be used |
| Phase 3 tests | `tests/test_backlog.py`, `tests/test_sprint_gates.py`, `tests/test_sprint_graph.py`, `tests/test_planning_routing.py`, `tests/test_index_lint.py` |
| Phase 4 tests | `tests/test_spec_gate.py`, `tests/test_planning_routing.py`, `tests/test_checks_handoff.py`, `tests/test_structured_choice_render.py` |
| Phase 5 tests | `tests/test_adr_gap_check.py` |
| Phase 6 tests | `tests/test_change_ladder_default.py` |
| Phase 7 tests | `tests/test_sprint_orchestration_render.py`, `tests/test_sprint_session_forks.py`, `tests/test_autopilot_hooks_run.py`, `tests/test_planning_routing.py` |
| Phase 8 tests | `tests/test_closing_message.py`, `tests/test_plan_mode_size.py`, `tests/test_task_list_mirroring.py`, `tests/test_structured_choice_render.py` |
| Phase 8, real use | Close one small and one larger task on each provider, in Portuguese. "Precisa de você" comes right after "Onde está", and an unverified check is still in the message |
| Codex copy of the review question, phases 4 and 8 | Render `commands/review.md` for Codex and confirm that the question block was replaced and the old wording is gone |
| Q1, if picked | `tests/test_sprint_gates.py`, `tests/test_checks_handoff.py` |

Two tests pin what is being replaced, and their steps update them: `tests/test_qa_auth.py` expects the old install hint (2.8), and `tests/test_closing_message.py` fixes the section order (8.2). None was run while drafting. No new test is proposed: these are instructions, and a test that repeats their wording would only block later edits.

### Attribution
- **mattpocock/skills**, **superpowers** at its current commit, **ponytail** and **pstack** (all MIT): only ideas are used, in our own words, credited in the changelog. The ADR-0061 amendment credits the first two, and ADR-0114 already credits ponytail.
- **pstack** is credited to its origin: Lauren Tan (poteto), `cursor/plugins/pstack`. `backnotprop/pstack` is a mirror of it with small edits.
- **tlc-spec-driven** (CC-BY-4.0 for the skill, MIT for its repository): only ideas are used, in our own words, with the same credit. Whoever implements this must not paste its sentences.
- **Codeminer42/skills** (`b12541d`, 2026-12-22, MIT, Copyright (c) 2026 Codeminer42): ideas from `user-qa` (gquaresma-cm42) and the screenshot-or-video test from `review-that-runs` (geeksilva97), in our own words. Credited in the changelog and the ADR-0054 amendment. No script, schema or template is copied.
- **Kc1t/alethe-orchestrate-skill** (`bcc53a6`, 2026-12-13, MIT, Copyright (c) 2026 Kauã Miguel): ideas for phase 7, in our own words, credited in the changelog. No code is copied.
- **ayghri/i-have-adhd** (`658a9d0`, 2026-12-10, MIT, Copyright (c) 2026 Ayoub Ghriss): ideas for phase 8, in our own words, credited in the changelog.
- **Text already copied from superpowers** in `discovery-mode`: step 1.7.

### Risks & Dependencies
- **Risk:** `interaction-patterns` grows by about 14 lines (472 today, 500 allowed) before its planned split. **Mitigation:** it stays under the limit, and `discovery-mode` shrinks.
- **Risk:** `product-analyst.md` has three lines of room. **Mitigation:** every edit there replaces text on an existing line.
- **Risk:** proof lines become a formality, written without a real run. **Mitigation:** QA runs its own check for each scenario, and `not verified` is an accepted answer.
- **Risk:** many `not verified` rows slow down frontend and mobile work. **Mitigation:** screens go to the existing Visual Check Gate, and one row can cover several items.
- **Risk:** the observable-result rule lowers parallelism on some scopes. **Mitigation:** only the first end-to-end sprint must go first; the layer-only exception stays.
- **Risk:** "check first" could be used to wave away real findings. **Mitigation:** without contradicting evidence the finding is applied.
- **Risk:** the ladder makes an agent skip a caller or a guard. **Mitigation:** scope comes before the rungs, correct behavior wins over fewer lines, the never-cut list grows, and the default stays off.
- **Risk:** a password, token or personal data ends up in a saved image. **Mitigation:** test accounts only, no sign-in form, no trace or session file, nothing from production by default, a git-ignored folder, nothing published. No tool checks the images, so this depends on the agent following the rule.
- **Risk:** evidence disappears when the worktree is removed, the workflow clears `.devteam-tmp/` or a new pass starts. **Mitigation:** the report says the files are temporary; the user copies what they want to keep.
- **Risk:** `qa-specialist.md` ends about 7 lines under its limit. **Mitigation:** a later addition moves the Evidence list to a reference file instead of cutting a rule.
- **Risk:** joined steps (7.3) make one agent's context too long. **Mitigation:** only steps on the same files are joined, and sprint tasks keep their own agent.
- **Risk:** a shorter reply hides something. **Mitigation:** the "never left for later" list in 8.1 and the limit rule in 8.2.
- **Depends on:** a browser driver in the project for QA to save files. Without one, QA still reports, with no files.
- **Assumption:** line numbers are those of `f181eba`. Find the text by its wording if the files have moved.

### Definition of Done
- [ ] Every approved phase is in place with the wording above, in its own commit when the user asks for commits, and no old copy remains
- [ ] The checks and the approved phases' tests pass
- [ ] Every protection in the safeguards table is present where the table says it stays
- [ ] Changelog, ADR amendments and generated agents are updated
- [ ] Scoped review returned and its in-scope fixes landed

### Scoped review (final step)
Per `CLAUDE.md` § Mandatory Scoped Review Before Done. Save `git status --porcelain` and `git diff` as the baseline when the plan is approved. Then run `code-reviewer` and `software-architect` in parallel (canonical rules change), and give both the safeguards table to check. Add `security-specialist` if phase 4, 5 or 8, or steps 2.7 and 2.8, are approved: they edit files under `scripts/`, and 2.7 decides what may be captured. Apply in-scope findings, rerun the checks, and allow at most one re-review.

## Open Decisions

**All 13 were settled by the user on 2026-12-30, each with the recommended option.** Where a phase lists options, the recommended one applies. Settling them does not authorize execution.

Decided earlier by the user: question rounds, observable sprint result, checking claims against the code, the middle ADR threshold, and the reading-load reduction as later, separate work.

| # | Question | Decision | Not chosen |
|---|---|---|---|
| 1 | Does a small change skip the full discovery step? (1.3) | Yes: its short plan, still approved by the user, is enough | Keep full discovery for every change |
| 2 | How to fix the uncredited superpowers text? (1.7) | Add its MIT notice | Rewrite the shared wording |
| 3 | The "simplest solution first" check that ships switched off (6.2) | Try it in one project, then decide | On for everyone now; leave it off |
| 4 | Which optional additions? | Q1 and Q2 | Q3 to Q7 |
| 5 | What does QA record? (2.7) | A screenshot per screen scenario; video only when an image is not enough | The same plus a video of the main flow; failures only |
| 6 | Which browser does QA use? (2.8) | The project's own driver, so files are saved | The in-app browser first: watched live, no files |
| 7 | Remaining usage before a long run (7.2) | Show it, and ask from 80% used | Show it, never ask; leave it out |
| 8 | Larger items L1 to L3 | None now; L2 first if a run is lost to a limit | Plan L2 now; plan L1 now |
| 9 | Reply formats (8.2, 8.3) | Move "Needs you" up and shorten step updates | Only one of the two; neither |
| 10 | How to fix `frontend-design`? (9.1) | Rewrite it as ours, keeping the license notice | Vendor the current upstream; remove it and rely on `impeccable` |
| 11 | How deep is the reviewer's identity check? (9.4) | One item, with evidence, at most a suggestion | Also a visual review by a fresh agent; no check |
| 12 | Keep the visual direction in `design-system.md`? (9.3) | Yes | No |
| 13 | Stop asking users to install a second `frontend-design`? (9.7) | Yes | Leave as is |

---
Approved for execution on 2026-12-30.
