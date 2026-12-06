**Status:** Merged into `main` on 2026-12-03 at the user's request, before the live check — steps 1–11 implemented, the three review-fix rounds done (§ Scoped review outcome, § Final review outcome), and the scoped review of the rebase, branch split and guard fix done with its fixes applied (code-reviewer, security-specialist, software-architect; no BLOCKING open); the autopilot ADR is ADR-0089 (main took 0086, 0087 and 0088); the always-on guard now fires only on a line naming the run records, including built, globbed and method-call forms; evidence: the merge of `feat/autopilot-overnight-runs` into `main`, with its commits `fix(hooks): refuse records writes that build the name or glob it mid-line` and `fix(hooks): refuse a records name built by a method call on the prefix`; open: the live Claude Code overnight check (ADR-0089 § 10, step 8 of the fix plan) has not run on any provider yet

## Plan — Autopilot: autonomous overnight runs with a deferred-decisions log

### Context
The user leaves long, already-decided work running overnight and wants it to run without interruptions, with every would-be interruption written down for a morning review. Unattended Run (ADR-0073) covers only headless `devteam workflow run` sessions and stops on any undeclared question; the Autonomous Sprint Protocol stops and asks on a merge conflict, a `[SPEC-DRIFT]` or an open BLOCKING finding; nothing handles provider permission prompts, an early `Stop`, compaction, or a durable log of assumptions.

**Revision 3 (approved):** `/devteam:sprint`, `/devteam:architect` and `/devteam:fullstack` default to autopilot after plan approval; `--attended` and the "Run attended" option opt out; no new preference key; the log is machine-local only.

### Scope
**In scope (v1, in-session autopilot driven by hooks):**
- Canonical skill `skills/shared/autopilot/SKILL.md` (pre-flight with decision sweep, decision policy classes A/B/C and the compounding rule, park, log entry, budget and end, morning report, review)
- `devteam autopilot` CLI with a machine-local run record and decisions log (`autopilot-runs/`)
- Hooks on every provider in `ALL_PROVIDERS`: arming, question guard, permission deny-and-log, stop continuation with caps, re-prime after compaction or resume, pause on user return, waiting-notice suppression
- `/devteam:autopilot` (`start`, `review [run]`, `stop`)
- Autopilot by default after plan approval in `/devteam:sprint`, `/devteam:architect` and `/devteam:fullstack`; `--attended` opts out
- An autopilot offer (a Run mode question) in the shared Execution Strategy Gate, shown when the approved plan has three or more implementation steps (reaches `backend`, `frontend`, `mobile` wherever they run the gate), and in `/devteam:refactor` on broad scope
- Reconciliation of interaction-patterns, orchestration, auto-routing, `software-architect` and `orchestrator`
- ADR-0089, amendments to ADR-0073 §7 and ADR-0080, notification `autopilot.finished`, docs, tests

**Out of scope:**
- Phase 2: a headless autopilot launched by the CLI through the ADR-0073 launch map
- v2 (`install.sh` / `update.sh`), deprecated — only v3 bind
- Desktop-app UI for runs and the log
- Auto-approving any prompt; automating merge, deploy, publish or release
- A committed Markdown copy of the log
- Autopilot in `plan`, `fix`, `review`, `release-qa`, `orchestrate`
- New `preferences.json` keys

**Phase 2 readiness (v1 leaves this ready, does not build it):** `run.json` carries `surface: "session"` (ADR-0089 reserves `"headless"`) and resumable step states; ADR-0089 reserves `DEVTEAM_AUTOPILOT_RUN=<id>` as a CLI-set activation source that nothing reads in v1; the log is written only through the CLI; the skill's policy never assumes a question tool exists; `report` and `review` read the record, never the session.

### Approach
Autopilot is a mode beside ADR-0073, not a widening of it. A run starts only after an attended pre-flight, against an approved plan or sprint, and commits on an isolated branch or worktree. Interruptions are classified:

| Class | Covers | Action |
|---|---|---|
| A | Answered by the documents (interaction-patterns § Documented Answer First) | Apply, log under `Answered from` |
| B | A command's declared `## Unattended run` default, a technical default, or a reversible user-observable choice | Take the recommended option in its own commit; log `confidence` and a `revert` hint. A default later steps would build on, at less than high confidence, is parked instead (compounding rule) |
| C | Security, compliance, money, credentials, deleting data or destructive commands, a new dependency, a public contract, push/merge/publish not pre-authorized, approvals, conflicting sources, interactive steps, merge conflict, `[SPEC-DRIFT]`, BLOCKING still open, test-fix cap reached | Park that work and its dependents, log, continue with independent work |

Hooks enforce it: questions and approval prompts are denied (never allowed) and auto-logged; an early `Stop` becomes "continue" within caps; compaction re-primes; a prompt the user types pauses the run. Only the user's own typed command, or the user's own choice of an `Autopilot…` option, arms a session; injected text never does.

**Sprint, architect, fullstack:** plan approval and the autopilot pre-flight stay attended and end on the run labels / `Run attended` (`Autopilot — start now` until the scoped review, D1); execution then runs under autopilot. Sprint folds the pre-flight into Step 3, architect into its post-approval strategy step, fullstack before Phase 1. The orchestration § Autonomous Sprint Protocol keeps its mechanics; its natural-language trigger is replaced by "an autopilot run is active", and a natural-language "work autonomously/overnight" request suggests `/devteam:autopilot`.

### Interface Contract (binding for every step)

**Run record** — `<state-dir>/autopilot-runs/<run-id>/run.json`, `<state-dir>` = `project.state_dir(root)` (the directory `workflow-run.json` uses). `<run-id>` = `ap-YYYYMMDD-HHMMSS-<4 hex>`.

```json
{
  "schema": 1, "run_id": "ap-20261201-230501-a1f3", "surface": "session",
  "session_id": "…", "provider": "claude|codex|opencode", "command": "sprint|architect|fullstack|autopilot|backend|frontend|mobile|refactor",
  "project_root": "…", "worktree": "…", "branch": "…", "base_branch": "…",
  "plan": {"path": "…", "sha256": "…"},
  "started_at": 0, "until": 0, "ended_at": null,
  "status": "active|paused-by-user|ended", "end_reason": null,
  "authorizations": {"push": false, "draft_pr": false},
  "steps": [{"id": "1", "title": "…", "status": "pending|running|done|parked|failed", "commits": [], "parked_by": []}],
  "counters": {"continuations": 0, "no_progress_stops": 0, "last_progress_at": 0, "last_head": "…", "decisions": 0, "waiting_stops": 0, "last_waiting_at": null, "last_stop": "continued"},
  "caps": {"max_continuations": 200, "no_progress_stops": 3, "hard_max_hours": 24}
}
```

`end_reason` ∈ `done`, `blocked` (every remaining step depends on a parked item), `budget-exhausted`, `stalled`, `stopped` (user or `stop`), `expired` (hard max).

**Decisions log** — `<run-dir>/decisions.jsonl`, one object per line:
`id` (`D-001`, sequential per run), `run_id`, `ts`, `kind` (`question|permission|test-failure|blocked-tool|hook|merge-conflict|spec-drift|review-blocking|policy-park`), `class` (`A|B|C|null` — `null` until the agent classifies a hook-captured entry), `step`, `agent`, `question`, `options` (list), `context`, `searched`, `taken`, `confidence` (`high|medium|low|null`), `reversibility` (`revert-commit|manual|irreversible|null`), `affected` (`{"files": [], "commits": [], "branch": "…"}`), `revert`, `blocks` (step ids), `source` (`hook|agent`), `status` (`open|accepted|changed|reverted|later`), `resolution`. Every text field passes `tasks.clean_line` / `clean_block` (secrets redacted, invisible characters removed), capped (question 500, context 1000, others 300 characters). No file content, prompt or tool output is stored.

**Arming** — `<state-dir>/autopilot-runs/armed/<session-id>.json`: `{session_id, provider, source: "typed|chosen", command, ts, expires_at}` (TTL 30 min). `start` consumes exactly one unexpired arming for the project; zero → refuse (`reason: "not_armed"`); more than one → conflict (`reason: "ambiguous_arming"`, lists them).

**Typed activation patterns** (first token of the user's own prompt; `--attended` anywhere in it disables arming): Claude `/devteam:autopilot`, `/devteam:sprint`, `/devteam:architect`, `/devteam:fullstack`; Codex `$devteam-autopilot`, `$devteam-sprint`, `$devteam-architect`, `$devteam-fullstack`; opencode the rendered names of the same four commands. **Chosen activation**: the user's answer to the question tool whose selected option label starts with `Autopilot` (the product name is never translated).

**CLI** — `devteam autopilot …`, every subcommand accepts `--path <dir>` (default cwd) and `--json`; store writes locked and atomic; exit codes per `CLAUDE-md/cli.md`.

| Subcommand | Kind | Contract |
|---|---|---|
| `arm --project-root <dir>` | hook-only | Reads the hook payload on stdin (UserPromptSubmit or PostToolUse of the question tool); writes an arming when the prompt or answer matches; silent, exit 0 always |
| `pause --project-root <dir>` | hook-only | Reads the UserPromptSubmit payload; an active run of that session becomes `paused-by-user` unless the prompt is an activation prompt or a recognised automation prompt; prints `{"paused": bool}` |
| `start --plan <file> --command <name> [--until HH:MM \| --for <hours>] [--allow push] [--allow draft-pr] --step "<title>"…` | agent | Default budget 12 h, hard max 24 h; refuses without an arming, on the base branch, with a dirty tree, or with an active run in the project; returns `{run}` |
| `status` | agent | `{run}` of the active or paused run, else `{"run": null}` |
| `defer --kind … [--class …] --question … [--option …]… [--taken …] [--confidence …] [--reversibility …] [--file …]… [--commit …]… [--revert …] [--blocks <step>]… [--step …] [--agent …] [--searched …] [--context …]` | agent | Appends an entry; returns `{entry}` |
| `defer --from-hook --project-root <dir>` | hook-only | Reads a question-tool or permission payload on stdin; appends a `source: "hook"`, `class: null` entry; prints `{"id": "D-007"}` |
| `note <D-id> [same optional fields as defer]` | agent | Enriches an entry; returns `{entry}` |
| `step <step-id> --status pending\|running\|done\|parked\|failed [--commit <sha>]…` | agent | Updates a step and progress counters; returns `{run}` |
| `park <step-id> --entry <D-id> [--blocks <step>]…` | agent | Marks the step and its listed dependents `parked`; returns `{run}` |
| `end [--reason …]` | agent | Ends the run, queues `autopilot.finished`; returns `{run}` |
| `resume [--until HH:MM \| --for <hours>]` | agent | Added during execution: a `paused-by-user` run becomes `active` again. Needs a fresh arming of the run's own session, from the user's typed `/devteam:autopilot resume` or the chosen `Autopilot — resume it`, consumed like `start`; the run keeps the authorizations it started with; resets the no-progress counters; a new budget stays within the hard max counted from `started_at`. Refuses `not_armed`, `no_paused_run`; returns `{run}` |
| `wait [--session <id>]` | agent | Added after the first live runs: records a one-shot waiting signal (`counters.wait_requested_at`, epoch) that lets the next Stop within 300 s end; returns `{run, wait_requested_at}` |
| `stop-check --project-root <dir>` | hook-only | Reads the Stop payload (a `wait` signal at most 300 s old, consumed, lets the stop end like the waiting marker); prints `{"block": bool, "reason": "…"}`. Never blocks when there is no active run, the run is paused or ended, `stop_hook_active` loops past caps, the budget or hard max is reached (then ends the run with that reason), the no-progress cap is reached (ends it `stalled`), or the last non-blank line of the last assistant message is `[//]: # (autopilot: waiting)` (the older `<!-- autopilot: waiting -->` is still accepted; each such stop is counted in `counters.waiting_stops` and reported) |
| `prime --project-root <dir>` | hook-facing | `{"active": bool, "lines": […]}`, at most 5 lines, for the session-start hint |
| `report [<run-id>]` | read | `{run, summary: {steps: {status: n}, decisions: {class: n, status: n}, parked: […], commits: […]}}`; without `--json`, the morning report in Markdown |
| `list` | read | `{runs: [{run_id, command, status, end_reason, started_at, ended_at, decisions}]}` |
| `show <run-id>` | read | `{run, decisions: […]}` |
| `resolve <run-id> <D-id> --status accepted\|changed\|reverted\|later [--resolution …]` | review | Returns `{entry}` |

**Hooks** — `user-prompt-submit/06-autopilot.sh` (arm, then pause), `post-tool-use/06-autopilot-consent.sh` (arm on a chosen `Autopilot…` option), `pre-tool-use/05b-autopilot-guard.sh` (with an active run: deny the question tools and the push/merge/publish/destructive shapes not authorized, auto-log through `defer --from-hook`, exit 2 with a reason that starts `[DEVTEAM:AUTOPILOT] Logged as D-nnn.` and tells the agent to apply `skills/shared/autopilot/SKILL.md` § Decision Policy), `scripts/hooks/autopilot-permission.sh` (deny + log approval prompts), `stop/98-autopilot-continue.sh` (exit 2 with the `stop-check` reason), session-start `compact|resume` hint from `prime`, and `session-waiting.sh` raising nothing while a run is active. Every hook is silent and exits 0 when no run is active and nothing matches.

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | ADR-0089 (decision, classes, arming, sprint/architect/fullstack default with `--attended`, Execution Strategy Gate offer, Autonomous Sprint Protocol trigger replaced, phase 2 reserved); amendments to ADR-0073 §7 and ADR-0080; index rows | `docs/development/adrs/0089-*.md`, `0073-*.md`, `0080-*.md`, `docs/development/adrs/README.md` | Medium | A |
| 2 | Canonical skill | `skills/shared/autopilot/SKILL.md` | High | A |
| 3 | `devteam autopilot` CLI per the Interface Contract; `autopilot-runs` in `MACHINE_LOCAL_RECORDS`; tests | `scripts/lib/devteam/autopilot.py`, `cli.py`, `paths.py`; `tests/test_autopilot_cli.py`, `tests/test_json_contract.py` | High | A |
| 4 | Hooks and provider wiring per the Interface Contract; tests over `ALL_PROVIDERS` | `scripts/hooks/**`, `scripts/lib/devteam/hooks.py`, `scripts/lib/codex_hooks_merge.py`, `opencode/plugin/dev-team-agents.ts`; `tests/test_autopilot_hooks.py`, `tests/test_hook_dispatchers.py`, `tests/test_session_waiting.py` | High | B |
| 5 | `/devteam:autopilot` (`start`, `review [run]`, `stop`) and its command-table row | `commands/autopilot.md`, `CLAUDE-md/commands.md` | Medium | B |
| 6 | Autopilot by default after plan approval in sprint, architect and fullstack: `--attended` parsing, attended pre-flight ending on `Autopilot — start now` / `Run attended`, park-and-continue in place of stop-and-ask, morning report and `end` at close, `argument-hint` | `commands/sprint.md`, `commands/architect.md`, `commands/fullstack.md` | Medium | B |
| 7 | Reconcile: Execution Strategy Gate Run mode question (three or more implementation steps); Autonomous Sprint Protocol trigger; interaction-patterns pointers (§ Unattended Run, § Sub-agent Question Relay, § Documented Answer First, Command Run Plan "Autonomous run" row, Review and Visual gates); `refactor.md` Run mode on broad scope; `software-architect.md` gate paragraph; `orchestrator.md` Route; auto-routing suggestion | `skills/architecture/orchestration/SKILL.md`, `skills/shared/interaction-patterns/SKILL.md`, `skills/shared/auto-routing/SKILL.md`, `commands/refactor.md`, `agents/software-architect.md`, `agents/orchestrator.md` | Medium | B |
| 8 | Notification `autopilot.finished` and the app's title/click mapping (ADR-0078) | `scripts/lib/devteam/autopilot.py`, notification docs, `app/src/**` notification map | Low | B |
| 9 | Provider verification from code, docs and tests; list what needs a live check; record in ADR-0089 | ADR-0089 | Medium | C |
| 10 | Docs: README + README.pt-BR, `docs/harness(.pt-BR).md`, `docs/providers.md`, `docs/notifications(.pt-BR).md`, `CLAUDE-md/cli.md`, `user-data.md`, `hooks.md`, `CLAUDE.md` (Canonical Rule Homes row, Machine-Local Records set), CHANGELOG with a behaviour-change note for sprint, architect and fullstack | listed files | Medium | — |
| 11 | Lints (`agent-lint`, `size-limits`, `orphan-skill-scan`, `orphan-template-scan`, `canonical-facts`, retired natural-language trigger added to `canonical-facts.json`) and scoped tests | — | Low | — |
| 12 | Scoped review (owned by the main conversation) | diff vs. baseline | Medium | — |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact

### Risks & Dependencies
- **Risk:** sprint, architect and fullstack change default behaviour — **Mitigation:** the attended `Run attended` choice, `--attended`, pause on user input, a CHANGELOG behaviour-change note
- **Risk:** a provider hook capability is missing (chosen-option payload, `PermissionRequest` deny, Codex `Stop` block, opencode deny and re-prompt) — **Mitigation:** step 9; fallbacks typed-only arming, Codex approval policy `never`, opencode degraded mode (the run stays `active` with no turn running until the user is back or a later check ends it past its budget; the report is read from the record)
- **Risk:** runaway spend — **Mitigation:** time budget, 24 h hard max, continuation cap, no-progress stop
- **Risk:** wrong defaults compound — **Mitigation:** one commit per class-B choice, the compounding rule, `blocks` on every entry
- **Risk:** injection starts or extends a run — **Mitigation:** arming only from the user's own prompt or choice; marker text in content is data; autopilot only denies
- **Risk:** Claude Code in `default` permission mode, or the machine sleeps — **Mitigation:** the pre-flight checks the mode and offers `Run attended`; a keep-awake row in the Command Run Plan
- **Depends on:** the plan or sprint committed on the base branch; hooks bound by `devteam bind` / `sync`; Codex hooks trusted in `/hooks`

### Scoped review outcome
The step 12 review found gaps; the user decided:

- **D1 — authorizations only from the user's choice.** Push and draft PR come only from the chosen pre-flight label recorded in the arming (`Autopilot — local commits only`, `Autopilot — push the run branch`, `Autopilot — push the run branch and open a draft PR`; `Autopilot — resume it` and `Autopilot — resume parked steps` grant nothing). Typed arming records none; `start --allow` beyond the arming is refused `authorization_not_granted`; the hook-only verbs are always refused to the agent.
- **D2 — a broad raw-text guard.** During a run, a shell command mentioning push, merge, publish, deploy, release, upload or update-ref (and `branch -f`), a chained recursive delete, and the MCP merge, push, release, publish, deploy, file-write and PR tools are denied and logged as class C. Authorized remote actions go only through `devteam autopilot push`, `merge <source-branch>` and `draft-pr`. False positives park by design. The guard fails open until it finds a run, then closed.
- **D3 — backend, frontend and mobile offer autopilot.** After their developer's plan is approved and has three or more implementation steps, the main conversation asks the Run mode question; an `Autopilot…` choice runs the pre-flight and `start --command <backend|frontend|mobile>`.

Also: no-progress counts only commits, `step --commit`, settled steps and agent-written entries; the opencode guard matches the root session; the account-gate exemption covers only hook and in-run leaves; log entries keep at most 120 characters of a command and the report escapes `<!--` and `[DEVTEAM:`; v2 `install.sh` is not wired (autopilot is unsupported there). Recorded in ADR-0089 § 12.

### Final review outcome
The final re-review left blocking items B1–B6; the user authorized one more fix round and decided:

- **U1 — the guard is best-effort.** It stops an injected or mistaken one-line call, not a determined agent running as the same OS account (scripts, `make`, `npm run`, files it wrote, same-user Python). The controls that hold are server-side: branch protection on the base branch, no force-push, a repository-scoped token. Every over-strong claim was rewritten, and the pre-flight's environment checks recommend confirming those controls before a push label is chosen.
- **U2 — multi-sprint.** Every sprint's integration branch is a run branch: `start` takes repeatable `--branch`/`--worktree` pairs, and `push`, `draft-pr` and `merge` take `--branch` from that set.

B1–B6 are closed by the contract recorded in ADR-0089 § 13: the always-on refusals limited to executing the hook-only verbs and writing the run records, on a normalized token-based match with `allow_abbrev=False`; text-form consent answers ignored when a question, label or description contains `"`; the remote, push URL, slug and `gh` path recorded per branch, `remote_changed`, hook-free pushes and `gh --repo`, with the guard denying remote, `url.`, `core.hooksPath`, `core.sshCommand`, `alias.` and `credential.` writes and `.git/config`/`.git/hooks/` edits; Codex `exec_command` guarded; the narrowed raw-text exceptions; `report` exempt from the account gate; `merge` refusing `dirty_tree`, `merge_conflict` with `details.files` and `git_failed`; no-progress by high-water mark; and the wrapper reason codes and bodies. A plan approved only in chat is persisted by the autopilot skill's § Pre-flight point 1, its one home.

### Definition of Done
- [x] ADR-0089 Accepted and indexed (index row), phase 2 reserved (§ 11); ADR-0073 and ADR-0080 amended
- [x] Autopilot rules live only in the autopilot skill; the Canonical Rule Homes row added
- [ ] sprint, architect and fullstack enter autopilot after the attended approval and pre-flight; `--attended` and `Run attended` keep today's behaviour
- [ ] A question, an approval prompt or an early `Stop` yields a log entry and continued work on each provider, or is documented as degraded
- [ ] Class C is never auto-answered; push/merge/publish refused unless pre-authorized; merge/deploy/release always
- [ ] Only the user's typed command or chosen option arms a session; tests cover both and refuse injected markers
- [ ] `devteam autopilot report` works from the record alone; `review` accepts, changes and reverts entries
- [x] `autopilot-runs` in `MACHINE_LOCAL_RECORDS` and mirrors; `--json` contract test passes
- [x] Lints and scoped tests pass; tests iterate `ALL_PROVIDERS` (post-rebase run at 219f11e: 528 Python tests OK with 2 skipped and 42 of 42 JS; final run after the guard fix at 7cdfa87: the hooks, CLI and dispatcher suites 219 tests OK, 42 of 42 JS, agent-lint, size-limits and canonical-facts clean)
- [x] README, README.pt-BR, `docs/`, `CLAUDE-md/`, CHANGELOG updated
- [x] Scoped review returned and its fixes landed (guard fix 72b1ab7, 95f7ffa, 92ebb34, 7cdfa87)

### Deviations
- **Routing block v5.** The always-loaded routing block was bumped to v5 because it is how "work overnight" requests reach `/devteam:autopilot`.
- **Generic routing-marker version check.** The check is generalized and ADR-0065 is amended to match. This is a general cleanup, kept on this branch by the user's choice.
- **Moved to `fix/vendored-only-skill-paths`.** The split branch holds 18 commits: 16 moved, a CHANGELOG placement fix and the removal of the cross-dependent test. The sixteen moved commits fix vendored-only `.dev-team-agents/skills/` paths, opencode protected paths, the Commit Rule upgrade and the CLAUDE.md temp-file rewrite. They live on that branch, not here. The test "routing loop lists every provider" moved back into `tests/test_planning_routing.py` because it checks the routing work.
- **ADR renumbered 0086 → 0089.** Main took 0086, 0087 and 0088 in the meantime; commit fa2bbe5 carries the renumber.
