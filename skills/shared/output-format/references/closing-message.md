# Closing Message

The single definition of how an activity closes, the title rule included. `output-format` § Delivery Confirmation Heading points here.

## When It Applies

Use it for the last message of an activity the user asked for: a task, a stage, a sprint, a delivery, a check, a commit or merge, an investigation.

It does not apply to a plan, a progress update, an ordinary answer, or a sub-agent report. A sub-agent that performed a delivery opens its final summary with the same title line, so the main conversation relays it unchanged.

## Title

The first line is a level-2 heading with one icon and the result in one line, so the outcome is visible at a glance. Write it in the user's language. The one exception is the investigation variant with no change, whose title is the conclusion with no icon.

The title names the target and, when known, the version, commit or tag: `## ✅ Production updated to 46d38f1`. It is required even on a two-line confirmation, and it overrides the Readability Rule's "headers only when the content needs navigation".

| Icon | Meaning |
|---|---|
| `✅` | Done and verified. An approval that blocks nothing keeps `✅`. Already current, nothing to change, also keeps `✅`. |
| `⚠️` | Done with a part missing, something unverified, or a blocker ahead. |
| `❌` | Not done. |

## Sections

A section with no content is left out. The order is fixed.

Section headings, not just the title, follow the user's language. When the per-prompt `[DEVTEAM:CLOSING]` line prints labels in the user's language, use them; translate the English ones for any label it does not give in that language. 📌 is the only other section icon.

| # | Section (en / pt-BR) | When | Shape and limit |
|---|---|---|---|
| 1 | `## ✅`, `## ⚠️` or `## ❌` + result | Always | One line naming the task |
| 2 | Summary, no heading | Always | 1 or 2 sentences |
| 3 | **Where it is:** / **Onde está:** | Files or git changed | One line: branch, commits, push |
| 4 | `### 📌 Needs you` / `### 📌 Precisa de você` | Only the user can do it | Numbered, starts with a verb, says what it blocks |
| 5 | `### Delivered` / `### Entregue` | 2 or more deliverables | Table from 3 items, else a list. Up to 5 |
| 6 | `### Verification` / `### Verificação` | 2 or more checks, or anything unverified | Table. What did not run comes last, with `⚠️` |
| 7 | `### Risks` / `### Riscos` | A real risk exists | Up to 3: problem and recommendation |
| 8 | `### Out of scope` / `### Fora do escopo` | Something was noticed and not handled | Up to 3, one line each |
| 9 | `### Next step` / `### Próximo passo` | There is a continuation | One recommendation, 1 or 2 sentences |

Rules that apply across sections:

- Status is honest. Unverified work never appears as passed. Anything unverified sets `⚠️` in the title.
- Work the agent can do goes under Next step. Only actions a user alone can take go under Needs you.
- A limit cuts lines, never facts. When items are left out, the last line says how many and where they are. For Risks and Out of scope, that line names each one.

## Final Question

- Ask once, and only when a real decision exists. No decision, no question.
- Ask in the host's next-step box when it has one. Otherwise ask through the question tool. Without the tool, use a numbered list.
- Options come from Next step, recommended first.
- The question repeats the result in a few words, for apps that fold the text written before it.
- When a review or visual gate applies, the gate is the question.

## Variants

| Variant | What changes |
|---|---|
| Small task | Title and 1 to 3 lines, no sections |
| Stage or sprint | Full format, with an `### Agents` / `### Agentes` table after Verification |
| Partial or blocked | `### What blocked it` / `### O que bloqueou` (cause and what was tried) right after the summary |
| Delivery (deploy, push, release) | The title carries target and version |
| Commit or merge | The title carries count and branch, then the commit list |
| Investigation, no change | The title is the conclusion, with no icon. Evidence as `file:line`, and "No file changed" |
| Autopilot | A title above the CLI report, which stays intact |

## Fixed Output

A command's fixed or verbatim output keeps its wording, and the title goes above it. A report that a command owns keeps its body: health-check, up, spec, release-qa, the audit body, and the autopilot morning report.

A reply that only presents review or QA findings keeps their own format and gets no title from this file: `.dev-team-agents/skills/shared/review-result/SKILL.md` § Findings Presentation (a `# 🔍` first line, or no title on a clean review). A reply that also closes a delivery or an implementation opens with this title, above that layout.

## Examples

Full stage close (verification has an unrun check, so the title is `⚠️`):

```markdown
## ⚠️ Stage 2 done: login rate limit, load test not run

Login returns 429 after five failed attempts from one address in a minute.

**Where it is:** branch `feat/login-limit`, 3 commits, pushed.

### 📌 Needs you
1. Grant staging access, so the load test can run.

### Delivered
- Rate limiter middleware
- Login route wired to the limiter

### Verification
| Check | Result |
|---|---|
| Unit tests for the limiter | Passed |
| Load test against staging | ⚠️ Not run: no staging access |

### Agents
| Agent | Result |
|---|---|
| backend-developer | Done |
| qa-specialist | Partial: load test not run |

### Next step
Run the load test on staging, then merge.
```

Small task:

```markdown
## ✅ Typo fixed in the upload error message

Changed "fialed" to "failed" in `src/upload/errors.ts`. No other file changed.
```

Blocked result:

```markdown
## ❌ Database migration not applied

The migration stopped at step 3: the `orders` table has rows with a null `region`.

### What blocked it
Cause: 14 rows have no region. Tried: a default value, which the schema owner has not approved.

### 📌 Needs you
1. Choose a region for the 14 rows, or confirm the default `global`. The migration waits for this.
```
