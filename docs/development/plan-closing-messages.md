# Plan — one format for end-of-activity messages

**Status:** Implemented — merged into local `main` at c05d19d on 2026-12-25, not pushed (approved 2026-12-25 by the user in chat)

### Context
Closing messages vary from session to session. Sections such as "O que existe agora", "Pendências" and "Próximo passo" are improvised by the model: no rule in the repository defines them. `output-format` has a delivery heading, but it never reached the session the user reported, and `plan-mode`, `orchestration`, `worktree` and `architect` each define their own weaker close.

### Approved decisions
| # | Decision | Choice |
|---|---|---|
| 1 | Format | The standard below |
| 2 | "Needs you" position | At the end, next to the next step and the question |
| 3 | Routing block in bound projects | Not touched; the adjustment can join the v9 bump planned on `feat/environment-catalog` |
| 4 | Strategy | Isolated worktree from `main`, autopilot, local commits only |

### Scope
**In scope:**
- One canonical home for the format and a short per-prompt reminder, on every provider in `ALL_PROVIDERS` (claude, opencode, codex)
- Pointers in place of the duplicated closing formats
- Tests, ADR and documentation

**Out of scope:**
- CLI output, review findings (`review-result`), the autopilot morning report, and the reports that belong to a command (health-check, up, spec, release-qa, the audit report body)
- The routing block (`auto-routing`) and the installed copy under `.dev-team-agents/`
- The "Hand off" lines of the commands: they already fit the "Next step" section

### The standard
A section with no content is left out. The order is fixed.

| # | Section (en / pt-BR) | When | Shape and limit |
|---|---|---|---|
| 1 | `## ✅`, `## ⚠️` or `## ❌` + result | Always | One line naming the task |
| 2 | Summary, no heading | Always | 1 or 2 sentences |
| 3 | **Where it is:** / **Onde está:** | Files or git changed | One line: branch, commits, push |
| 4 | `### Delivered` / `### Entregue` | 2 or more deliverables | Table from 3 items, else a list. Up to 5 |
| 5 | `### Verification` / `### Verificação` | 2 or more checks, or anything unverified | Table. What did not run comes last, with ⚠️ |
| 6 | `### Risks` / `### Riscos` | A real risk exists | Up to 3: problem and recommendation |
| 7 | `### Out of scope` / `### Fora do escopo` | Something was noticed and not handled | Up to 3, one line each |
| 8 | `### 📌 Needs you` / `### 📌 Precisa de você` | Only the user can do it | Numbered, starts with a verb, says what it blocks |
| 9 | `### Next step` / `### Próximo passo` | There is a continuation | One recommendation, 1 or 2 sentences |

**Title icon.** ✅ done and verified; an approval that blocks nothing keeps ✅. ⚠️ done with a part missing, something unverified, or a blocker ahead. ❌ not done. The only other section icon is 📌.

**Language.** Headings follow the user's language, with fixed labels in `en` and `pt-BR`.

**Final question.**
- Asked through the question tool, never in prose, and asked once. Without the tool, a numbered list.
- When the host app has its own next-step box, the question goes there and is not repeated through the question tool.
- Options come from "Next step", recommended first.
- When a review or visual gate applies, the gate is the question.
- No real decision, no question.

| Variant | What changes |
|---|---|
| Small task | Title and 1 to 3 lines, no sections |
| Stage or sprint | Full format, with an `### Agents` / `### Agentes` table after Verification |
| Partial or blocked | `### What blocked it` / `### O que bloqueou` (cause and what was tried) right after the summary |
| Delivery (deploy, push, release) | The title carries target and version |
| Commit or merge | The title carries count and branch, then the commit list |
| Investigation with no change | The title is the conclusion, no icon; evidence as `file:line`, and "No file changed" |
| Autopilot | A title above the CLI report, which stays intact |

### Approach
The rule lives in `skills/shared/output-format/references/closing-message.md`, a small file that is cheap to read. A new `user-prompt-submit` hook prints one `[DEVTEAM:CLOSING]` line with the section order and the file path, about 130 to 150 tokens per prompt (estimate). Claude Code and Codex already add that stdout to the context; the opencode plugin has to relay the line.

Rejected:
- **Routing block only:** many bound projects have no block or an older one.
- **Session start only:** opencode discards that text, and the rule fades in long sessions.
- **Stop hook that validates the close:** it acts after the message and forces a repeat.
- **Editing every command with a "Hand off" line:** it duplicates the rule.

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Record the ADR | `docs/development/adrs/0128-*.md`, `docs/development/adrs/README.md` | Low | --- |
| 2 | Write the rule and widen the scope of the title rule | `skills/shared/output-format/references/closing-message.md`, `skills/shared/output-format/SKILL.md`, `skills/shared/plain-language/SKILL.md` (exemption) | Medium | A |
| 3 | Hook and opencode relay | `scripts/hooks/user-prompt-submit/07-closing-format.sh`, `opencode/plugin/dev-team-agents.ts` | Medium | A |
| 4 | Replace duplicated formats with pointers. `plan-mode` keeps the total time, `orchestration` keeps the Agents table and `NOT RUN`, WORKTREE SUMMARY becomes the "Where it is" line, `audit` keeps its report body | `skills/shared/plan-mode/SKILL.md`, `skills/architecture/orchestration/SKILL.md`, `skills/shared/worktree/SKILL.md`, `commands/architect.md`, `commands/audit.md` | Medium | B |
| 5 | Tests over `ALL_PROVIDERS` that fail when a provider is added without a case; labels in both languages; the removed formats stay out | `tests/test_closing_message.py` | Medium | B |
| 6 | Documentation | `README.md`, `README.pt-BR.md`, `CHANGELOG.md`, `CLAUDE-md/hooks.md`, `CLAUDE-md/authoring-standards.md`, `docs/providers.md` | Low | B |
| 7 | Check real closes on the Claude app, a terminal, opencode and Codex | none | Low | --- |
| 8 | **Scoped review:** `code-reviewer`, `security-specialist` and `software-architect` in parallel, in-scope fixes, lints | touched files | Medium | --- |

### Risks & Dependencies
- **Risk:** the model ignores the line — **Mitigation:** it repeats on every prompt and carries the section order. It guides the model; it does not guarantee the format.
- **Risk:** compaction in the middle of a turn drops the line until the next prompt — **Mitigation:** accepted and recorded in the ADR.
- **Risk:** an app folds the text written before the question — **Mitigation:** checked in step 7; the question repeats the result in a few words.
- **Risk:** `feat/environment-catalog` plans to edit `orchestration`, `authoring-standards`, the READMEs and `CHANGELOG.md`, and uses ADRs 0126 and 0127 — **Mitigation:** small hunks, ADR number 0128.
- **Depends on:** a published version and `devteam update` to reach bound projects.

### Definition of Done
- [x] The line reaches the model on Claude, opencode and Codex, with a test (opencode 2.x could not load the plugin, see ADR-0128; resolved by ADR-0129)
- [x] One definition of the close exists, and the old formats point to it
- [x] A small task closes with no sections
- [ ] Real closes were seen on the four environments (seen in the Claude Code CLI only, print mode; the Claude app, opencode and Codex were not seen)
- [x] Lints and scoped tests pass (`test_skill_path_resolution` still fails on `06-autopilot.sh:49`, as on `main`)
- [x] READMEs in sync
- [x] Scoped review done
