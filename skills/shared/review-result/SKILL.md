---
name: review-result
description: Findings table, clean-verdict evidence, review loop and the closing review-result marker.
---

# Review Result Marker

A review or QA pass moves the session's tasks into the task board's **In Review** column. The board
learns the outcome only from this marker; without it the cards show **result not read** and stay in
review. Design: `docs/specs/task-board.md` § In Review.

## Rule

The last line of the final report of any review or QA pass is exactly:

```
<!-- review-result: findings=N -->
```

| Field | Value |
|-------|-------|
| `N` | Number of findings the user must act on: every blocking or non-blocking defect, gap or failed check you reported. `0` means the work passed |

- Emit it once, as the last line of the report.
- Count what you reported, not what you considered: a finding you dropped as speculative is not counted.
- A pass that could not run (missing environment, nothing to review) emits no marker — say why instead.
- Parallel reviewers each emit their own marker; the board sums the markers of distinct reports. A report counts once, by its last marker, so never repeat a marker earlier in the same report.
- A routing-only pass (`code-reviewer` in router mode, which only delegates) emits no marker: the specialists it spawns each emit theirs.
- Do not emit it from a pass that is not a review or QA of work done (planning, implementation, docs).

### Optional Canvas detail signal

Before the final marker, a reviewer may add one machine-readable comment for the local Canvas:

```
<!-- review-details: {"findings":[{"id":"reviewer:1","severity":"BLOCKING","disposition":"open","title":"Specific title","location":"path:line"}]} -->
```

`id`, `severity`, `disposition`, and `title` are required. `id` is stable: a re-review that
changes a finding to `resolved`, `deferred`, or `not_done` must reuse the original id rather than
create a disconnected row. Severity is exactly `BLOCKING`, `SUGGESTION`, `NITPICK`, or `QUESTION`;
disposition is exactly `open`, `unknown`, `resolved`, `deferred`, or `not_done`. This signal is optional and
never replaces the final `review-result` marker. `N` equals only the detail rows whose disposition
is `open` or `unknown`; historical `resolved`, `deferred`, and `not_done` rows do not increase it.

## Findings Table

The closing index of a review or QA report: one row per finding the report raised, placed before
the marker. It does not replace the agent's own report sections — it indexes them, so
the marker can count them and the [Review Loop](#review-loop) can compare rounds. `N` in the marker
is the number of current actionable rows. Historical lifecycle outcomes (`resolved`, `deferred`,
`not_done`) appear only in the optional Canvas detail signal and retain their stable ids.

| # | Severity | Finding | Location | Evidence |
|---|----------|---------|----------|----------|
| 1 | BLOCKING | [specific title] | `path:line` | [failing command, test, or the rule/contract it violates] |

| Column | Rule |
|--------|------|
| Severity | The labels of `.dev-team-agents/skills/shared/pr-review/SKILL.md` — `BLOCKING`, `SUGGESTION`, `NITPICK`, `QUESTION` — never a second vocabulary; rows ordered most severe first. An agent whose report grades differently writes the mapped label: `BLOCKER`, `CRITICAL` → `BLOCKING`; `MAJOR`, `HIGH`, `MEDIUM` → `SUGGESTION`; `MINOR`, `LOW`, `INFO` → `NITPICK`; `ISSUE` → `SUGGESTION` (impact `high` or `med`) or `NITPICK` (impact `low`); a line tagged `unverified` → `QUESTION`, whatever its gate tag. `PASS` lines are not findings and get no row |
| Finding | Specific enough to tell two findings apart — never "improve error handling" |
| Location | `path:line` when the finding has one; `—` for a general finding |
| Evidence | What makes it real: a reproducible failure, command output, or a named rule. A row without evidence is speculation — drop it |

The detail of each finding stays in the agent's own report sections; the table repeats only what
tells findings apart.

## Findings Presentation

How findings reach the user: the reply in the main conversation that presents the result of any
review or QA pass (`/devteam:review`, a review asked in plain language, a synthesis of several
reviewers). A spawned reviewer still returns its Findings Table; whoever talks to the user turns
those rows into this layout, merging duplicates across reviewers. Audit and conformance reports keep
their own formats, and a PR comment keeps the format of `.dev-team-agents/skills/shared/pr-review/SKILL.md` § PR Comment Gate.

```markdown
# 🔍 Review result

**1 blocking, 1 suggestion, 1 nitpick**

| # | | Finding | Where |
|---|---|---|---|
| 1 | 🔴 | Request has no timeout | `src/cart/refresh.ts:21` |
| 2 | 🟠 | Button stuck after an error | `src/cart/panel.ts:1026` |
| 3 | 🟡 | Request runs with an empty cart | `src/cart/panel.ts:980` |

---

# 🔴 Blocking

### 1. Request has no timeout
`src/cart/refresh.ts:21-30`, `src/cart/panel.ts:1022-1035`

> On a stalled connection the customer cannot finish the purchase.

- **Details:** the `fetch` can hang without resolving or rejecting, so the button stays disabled.
- **Fix:** abort after ~3 s and release checkout on timeout, with a test.

---

# 🟠 Suggestion

### 2. Button stuck after an error
`src/cart/panel.ts:1026-1036`

> If the refresh fails, the customer is left with a disabled button.

- **Details:** the check never settles when the refresh promise rejects.
- **Fix:** release the button in every case, with `.finally`.

---

# 🟡 Nitpick

- **3. Request runs with an empty cart** (`src/cart/panel.ts:980`): return early when the cart is empty.
```

| Element | Rule |
|---------|------|
| Title | `# 🔍` + the fixed title text, first line of the reply (see Delivery for the one exception) |
| Count line | Bold, under the title: the count per level, comma-separated, only the levels present |
| Overview table | One row per finding, in number order: `#`, the level icon, a short title, the first `path:line` (`—` when none). Omitted when there is only one finding |
| Separators | A `---` line before each level section: after the overview table, or after the count line when the table is omitted |
| Level section | `#` + icon + label, most severe first; a level with no findings is omitted |
| Blocking and Suggestion | One block per finding: `###` + number + title; the `path:line` locations on their own line, comma-separated (omitted for a general finding); the impact on the user or the business as a `>` quote (omitted when there is none: never invent one); then the `Details`, `Fix` and `Evidence` bullets. `Evidence` is omitted only when `Details` already states what makes the finding real |
| Nitpick | A bullet list, one line per finding: bold number and title, the first `path:line` in brackets when there is one, then the fix |
| Question | A bullet list, one line per finding: bold number and question, the first `path:line` in brackets when there is one, then the context the user needs to answer |
| Numbering | Assigned in severity order (all blocking first, then suggestions, nitpicks, questions), continuous across levels, identical in the table and the sections; renumbered after merging reviewers |
| Zero findings | No title, table or sections: the **Verified:** line of § Clean Verdict Evidence |
| Delivery | A reply that is also a delivery opens with the `## ✅` heading of `.dev-team-agents/skills/shared/output-format/SKILL.md` § Delivery Confirmation Heading, then a `---` line, then this layout unchanged (or only the **Verified:** line when there are zero findings) |

The `#` headings override the Readability Rule's "headers only when the content needs navigation" of
`.dev-team-agents/skills/shared/output-format/SKILL.md`; everything else in that skill still applies.

### Level Labels

| Severity | Icon | `en` singular, plural | `pt-BR` singular, plural |
|----------|------|-----------------------|--------------------------|
| `BLOCKING` | 🔴 | blocking, blocking | bloqueante, bloqueantes |
| `SUGGESTION` | 🟠 | suggestion, suggestions | sugestão, sugestões |
| `NITPICK` | 🟡 | nitpick, nitpicks | leve, leves |
| `QUESTION` | 🔵 | question, questions | pergunta, perguntas |

- Use the form matching the count: lowercase in the count line, first letter capitalized in the level heading.
- Another language translates the `en` column.
- Fixed texts in `en`: title "Review result", table headers "Finding" and "Where", bullets `Details`, `Fix`, `Evidence`.
- Fixed texts in `pt-BR`: title "Resultado do review", table headers "Finding" and "Onde", bullets `Detalhes`, `Ajuste`, `Evidência`.

## Clean Verdict Evidence

`findings=0` claims the work passed, so it must rest on something executed in this pass or handed over in a current `Checks` row, not on
reading the code and finding it plausible. A report with zero findings carries one line above the
marker:

```
**Verified:** <command or check that ran in this pass> → <result>
```

A handed-over row uses this form instead:

```
**Verified:** handed over (`Checks` row: <command>, State <hash>) → <result>
```

- List each check that ran in this pass (tests covering the diff, a lint, a reproduction of the original bug). Which tests to run is decided by `.dev-team-agents/skills/shared/scoped-test-execution/SKILL.md`.
- A handed-over row uses the second form and counts only while its `State` matches the current tree (`scoped-test-execution` § Checks Handoff).
- When nothing could be executed (no test setup, missing environment), say so on that line — `**Verified:** nothing executable — <reason>; verdict is from reading only`. Never omit the line.
- Mocks, prose or the author's intent are not evidence when running the code was feasible.

## Review Loop

The fix-and-re-review loop an orchestrator runs after the user chose to apply findings. Owned by the
main conversation or the outermost command, never by a spawned reviewer.

| Point | Rule |
|-------|------|
| **Round** | One round = the reviewers run, the findings are applied. Round 1 is the original review |
| **Prompt** | A review prompt gives the scope, the requirements and the checks already run. It never states the expected verdict, plays down a risk or names a finding to leave out |
| **Re-review** | After applying, re-spawn only the reviewers whose last report had a `BLOCKING` or `SUGGESTION` row, on the same target. Each prompt carries that reviewer's previous Findings Table and asks it to confirm each row is fixed and to report regressions the fixes introduced |
| **Cap** | 3 rounds in total |
| **Checks** | A fix round reruns checks only for its own fix (`scoped-test-execution` § Checks Handoff); unaffected `Checks` rows carry over |
| **Check first** | Before applying a finding, confirm it against the current code. If it is wrong, leave the code alone and send the finding back in the re-review with the file, line or command output that contradicts it. Without such evidence, apply it. The reviewer withdraws it or answers with evidence. If they still disagree, it goes to the user as a decision (`blocked`). The final summary lists each finding that was not applied, with the reason |
| **Apply** | "Apply all" applies `BLOCKING` and `SUGGESTION` rows of later rounds without asking; `NITPICK` rows are listed; `QUESTION` rows go to the user. "Apply selected" asks again each round. A fix that needs a new file, a behavior change or anything outside the reviewed scope is asked about, never applied silently |

The loop ends in exactly one terminal state, reported in one line (`Review loop: clean after 2 rounds`):

| State | When |
|-------|------|
| `clean` | No re-spawned reviewer returned a `BLOCKING` or `SUGGESTION` row; a reviewer with `findings=0` carries its **Verified:** line. Remaining `NITPICK` rows are listed, not looped on |
| `exhausted` | Round 3 ended with findings left |
| `stalled` | Two consecutive rounds returned the same findings — same Location and Finding — so applying is not making progress |
| `blocked` | Every remaining finding needs a user decision (a `QUESTION` row, scope, behavior change, missing environment) |

On any state other than `clean`, list the remaining rows and ask with `AskUserQuestion` whether to
keep fixing them by hand or leave them open. Never start a fourth round, and never mark a finding
resolved without a reviewer confirming it.
