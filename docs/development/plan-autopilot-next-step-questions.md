# Plan — clickable next steps in the autopilot flow

**Status:** Approved — 2026-12-25, by the user in chat; implementation on branch `feat/autopilot-next-step-quiz`

### Context
Autopilot tells the user to type `/devteam:autopilot stop|review|resume` when a run starts, pauses and ends. The user should pick an option of a question and have the agent do it. The commands keep working for whoever types them.

### Approved decisions
| # | Decision | Choice |
|---|---|---|
| 1 | Run ended by the `Stop` hook (`budget-exhausted`, `expired`, `stalled`) | The hook blocks exactly once, giving the agent one closing turn for the report and the question |
| 2 | Always-loaded routing block | Bumped v7 → v8, so "work on your own" requests get a question instead of a command |
| 3 | Strategy | Isolated worktree, autopilot, local commits only |

### Scope
**In scope:** user-facing text at start, pause, status, end, `resume` refusals and natural-language requests; the closing turn; tests, docs and ADR.

**Out of scope:** guard rules, consent labels (`CHOSEN_LABELS`), `--json` keys, attended closes of other commands, the app's Settings screen, command reference tables (README, `docs/providers.md`, `CLAUDE-md/cli.md` as a reference).

### Facts the design rests on
- While a run is `active` the guard denies the question tool in the owning session and logs it as a decision. Paused, ended, or in another session, the question passes. So no question is possible mid-run.
- Any typed prompt pauses the run, except automated prompts and prompts that arm. A paused run is not continued by the `Stop` hook and holds its branch until resumed, ended or past 24 h.
- Choosing `Autopilot — resume it` arms the resume; any other answer to that question disarms. Free text never arms.
- When `stop_check` ends a run it returns `block: false` today, so the agent gets no turn for the report. An ended run falls into `skip`, so one block at the end cannot loop.
- Only the owning session may run `end`.
- The pause hint is cut at 300 characters, and opencode delivers it as information, so the rule lives in the skill, not only in the hint.

### Approach
A new section `## Next-step Questions` in `skills/shared/autopilot/SKILL.md` is the one home of every question below. Commands, agents and hooks point to it and never restate it. Labels are translated to the user's language, except those starting with `Autopilot`, which stay exact. No other label may start with `Autopilot`. User-facing text in these states names no command.

**1. Active (no question).** Plain text: working until HH:MM on branch X with what the label granted; to stop, review or change something, write any message here, which pauses the run and shows the options. The run id appears only with several live runs.

**2. Paused.** Asked once per pause, and again when the user brings the run up.

| Option | Does |
|---|---|
| `Autopilot — resume it` (recommended in the description, with the time left) | Resumes from the first open step |
| Review what was decided | § Review, then asks again without this option |
| End the run | `end --reason stopped`, the report, then question 3 or 4 |
| Leave it paused | Nothing; the description says when it expires |

A real instruction in the user's message is carried out first and the question closes that same reply. "Stop" or "review" is executed directly. "Continue" gets the question, because free text never arms.

**3. Ended with entries to review.** Order: report, `end`, question, which states steps done and decisions to review.

| Option | When | Does |
|---|---|---|
| Review the N decisions (Recommended) | Always in this state | § Review, then asks again with what is left |
| Continue the remaining steps | A step is neither done nor parked | § Pre-flight points 3–5 and 7 for those steps; the final label is what arms |
| Open a pull request | Commits and a remote exist, and the run opened no PR | The flow of `commands/pr.md` with its own confirmations, one PR per branch |
| Nothing now | Always | Closes |

**4. Ended with nothing to review.** Question 3 without the review option; recommended is continuing when steps remain, else the pull request. With only "Nothing now" left, nothing is asked.

**5. Ended by the hook.** In the closing turn: report, then question 3 or 4, with the reason in plain words. No new work starts in that turn. Child sprints of an orchestration do not ask; the root session does.

**6. Natural-language request to work alone.** "Prepare an autonomous run?" — Prepare it now (Recommended), which opens the attended pre-flight / Work with me here. Neither arms anything.

**Active run seen from another session:** Review so far / Leave it running, saying it can be ended only in the session that owns it.

### Points to change
| Point | File | Becomes |
|---|---|---|
| Start announcement | `skills/shared/autopilot/SKILL.md` § Pre-flight → Start | Text 1 |
| Pause, Stop | same, § Budget and End | Question 2; report then question 3 or 4 |
| Report's last row, ended by the hook | same, § Morning Report | Question 3, 4 or 5, after `end` |
| Natural-language request | same, § When It Applies; `agents/orchestrator.md` route row; `skills/shared/auto-routing/SKILL.md` | Question 6 |
| Existing run, Status, Stop | `commands/autopilot.md` | Text 1, question 2, 3 or 4; other-session question |
| Sprint close under a run | `commands/sprint.md` | The pull request option of question 3; the attended close is unchanged |
| Pause hint | `scripts/hooks/user-prompt-submit/06-autopilot.sh` | Points to question 2, no command, at most 300 characters |
| `resume` refusal hints | `scripts/lib/devteam/autopilot.py` | Ask for the `Autopilot — resume it` option |
| Report footer, deferred tracker write text | same | No command; "offered at the start of the next attended sprint" |
| Run ended by the `Stop` hook | same, `stop_check` | One single block, except for runs with an `orchestration_id` |

**Kept on purpose:** the `autopilot.finished` notification (names no command); continuation, re-prime and guard messages (for the agent); `devteam sync` when the consent hook is not wired (a question cannot fix it); on Codex without a question tool the question is a numbered list and resuming still needs the typed command.

### Steps
| # | Action | Agent | Files | Complexity | Par. |
|---|---|---|---|---|---|
| 1 | Next-step Questions section and pointers | `technical-writer` | `skills/shared/autopilot/SKILL.md`, `commands/autopilot.md`, `commands/sprint.md` | Medium | A |
| 2 | Closing turn, refusals, report and pause hint | `backend-developer` | `scripts/lib/devteam/autopilot.py`, `scripts/hooks/user-prompt-submit/06-autopilot.sh`, `scripts/hooks/stop/98-autopilot-continue.sh` (header) | Medium | A |
| 3 | Natural-language requests and routing block v8, with the v7 copy | `technical-writer` | `agents/orchestrator.md`, `skills/shared/auto-routing/SKILL.md`, `skills/shared/setup-health-check/` and every mirror of the block version | Medium | A |
| 4 | Amend ADR-0089 | `software-architect` | `docs/development/adrs/0089-*.md`, its index row if needed | Low | A |
| 5 | Tests, iterating `ALL_PROVIDERS` | `backend-test-specialist` | `tests/test_autopilot_cli.py`, `tests/test_autopilot_hooks_run.py`, `tests/test_planning_routing.py`, `tests/js/opencode-plugin.test.mjs` | Medium | B |
| 6 | Docs and `[Unreleased]` | `technical-writer` | `docs/harness.md`, `docs/harness.pt-BR.md`, `README.md`, `README.pt-BR.md`, `CLAUDE-md/cli.md`, `CLAUDE-md/hooks.md`, `CHANGELOG.md` | Low | B |
| 7 | Linters and scoped tests | main session | — | Low | — |
| 8 | Scoped review: apply in-scope findings, at most one re-review | `code-reviewer`, `security-specialist`, `software-architect` | the task's diff only | Medium | — |

**Providers:** `claude`, `opencode` and `codex`, none excluded. The opencode plugin already forwards `[DEVTEAM:AUTOPILOT]` lines. Hook registration does not change.

### Risks
- The guard is off in the closing turn. The text forbids new work, the turn is single, and `security-specialist` reviews it.
- A run left paused holds its branch. The option says when it expires.
- With the session closed, or if opencode does not continue the turn (unconfirmed live, ADR-0089 § 10), the question does not open by itself. The notification still fires and the status offers the review.

### Definition of done
- [ ] Start announcement, pause hint, `resume` refusals and report name no `/devteam:` or `$devteam-` command, with a test
- [ ] Every `Autopilot…` label in the questions exists in `CHOSEN_LABELS`, with a test
- [ ] A run ended by the hook blocks once and never twice on the three providers; a child sprint does not block
- [ ] Guard, consent and `--json` keys unchanged
- [ ] Linters and scoped tests pass; EN and pt-BR docs in sync
- [ ] Scoped review complete
