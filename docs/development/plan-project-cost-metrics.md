**Status:** Implemented — base feature merged; dashboard refinement validated on `codex/improve-project-metrics`, 2026-12-03.

## Plan — Project token and cost metrics

### Context

Execution traces already record token usage per agent activity, while the desktop Canvas exposes only
token totals. The approved feature adds stable API-list-price estimates at activity, turn and session
granularity, plus a project dashboard whose first tab summarizes the complete local trace history.

### Scope

**In scope:** provider-neutral usage segments, price snapshots, legacy estimates and coverage; additive
Canvas and insights contracts; Canvas costs; a first/default Metrics project tab; averages over completed
activities; all-status totals; trend, failure/interruption cost, provider/model distribution, cache savings,
p50/p90, Top 5 completed activities and agent usage; provider-parity and UI tests.

**Out of scope:** invoices, subscription/credit reconciliation, currency conversion, remote telemetry,
cross-project comparison, export, and mutation of legacy traces during reads.

### Approach

The CLI owns pricing and aggregation. Each new activity preserves per-model usage segments and the effective
USD-per-million rates used to estimate it; graph and insights consumers receive decimal strings plus explicit
usage/pricing coverage. Legacy spans are estimated from the current catalog without being rewritten. The app
validates the additive JSON, displays estimates with their basis, and never computes business totals itself.

### Steps

| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Record the approved spec, contract and snapshot decision | `docs/specs/`, `docs/development/adrs/` | High | --- |
| 2 | Normalize per-model usage and snapshot precise prices for every provider | `scripts/lib/devteam/usage.py`, `trace.py`, pricing catalog/resolver, opencode plugin | High | --- |
| 3 | Add cost/coverage to graph and project insights metrics | `graph.py`, `insights.py`, CLI JSON, Python tests | High | A |
| 4 | Add app contracts, bridge and defensive parsers | shared API, CLI operations, main/preload IPC | Medium | --- |
| 5 | Render Canvas costs and the complete first/default Metrics tab | renderer Canvas and project screens, renderer tests | High | B |
| 6 | Update observable docs and run focused verification | README files, changelog, scoped tests/checks | Medium | C |
| 7 | Run the repository's mandatory scoped review and apply in-scope findings | changed paths | High | --- |

### Risks & Dependencies

- API list prices are estimates, not invoices; every cost surface identifies that basis.
- Missing or stale rates never become zero; coverage and catalog timestamp stay visible.
- Tiered prices require request-level segments; aggregate-only legacy data is explicitly approximate.
- Decimal arithmetic precedes presentation rounding; JSON decimal strings avoid binary-float drift.
- Trace caps and absent provider data lower coverage rather than silently changing denominators.
- The implementation depends on ADR-0014, ADR-0041, ADR-0042 and ADR-0063.

### Definition of Done

- [x] New activities preserve all model segments and effective price snapshots for every provider.
- [x] Canvas displays activity, subtree/turn and session cost with honest coverage and legacy states.
- [x] Metrics is the first/default project tab and implements every approved KPI, chart and table.
- [x] Completed-only averages and all-status totals use deterministic, documented denominators.
- [x] Unknown/partial/legacy pricing never appears as an exact zero or fully priced ranking.
- [x] Additive CLI, parser, provider parity, accessibility and focused regression tests pass.
- [x] Public docs and mandatory scoped review are complete.


### Verification evidence

- App: 483 scoped tests passed across metrics, Canvas, graph contracts, project tabs, CLI operations and IPC; typecheck, scoped ESLint and production build passed.
- Backend: 170 tests passed across pricing, insights, execution trace and task graph. After the final bounds correction, 20 usage/pricing tests and two direct unsafe-usage/bounded-read regressions passed.
- Browser: real Metrics and Canvas components validated using isolated synthetic data; own $0.58, subtree $0.72 and session $1.30 remained distinct. Temporary preview and server were removed/stopped.
- Backend review had no remaining findings; frontend re-review resolved all five findings. Security re-review resolved the catalog finding; its residual usage/read bounds finding was subsequently fixed and verified by focused regressions and root reproductions, without a second re-review. QA accepted S1–S11.
- Spec tags, spec lint and diff whitespace checks passed. Existing unrelated spec-lint warnings remain outside this feature.
- Trace files above 64 MiB are explicitly excluded with incomplete-history coverage; estimates use API list rates, not invoices.

### Explicit review requested after implementation

The separate `devteam-review` pass applied nine unique findings (two were independently reported by more than one reviewer). The final limited re-review returned zero findings for backend, security, architecture and QA; frontend returned zero findings in its initial pass. See `review-project-cost-metrics.md` for dispositions and current verification evidence.

### Dashboard refinement

The approved follow-up adds a first-recorded-activity KPI, an inclusive UTC date range for a
full-width vertical trend chart, a structured coverage section, concise Top 5 labels, and bounded
token-descending rankings for canonical Dev Team Agents, providers and models. The trend range changes
only the chart population. The KPI uses the earliest valid nonfuture activity timestamp and reports
calendar years, months and days plus total days. Unknown coverage is explicitly unavailable; zero-token
activities remain represented. The app retains its legacy CLI fallback and renders recoverable IPC errors.

#### Refinement verification — 2026-12-03

- Isolated worktree: `.worktrees/codex/improve-project-metrics`, based on `75cddf16`.
  Dependencies and localhost preview were isolated. No production store was modified.
- Python: all 45 `test_insights` tests passed, including bounded daily/monthly/yearly trends,
  invalid/reversed dates, canonical agent filtering and stable token-descending rankings.
- App: 122 scoped backend/parser/IPC tests and 24 frontend/parser tests passed in their respective runs;
  these overlapping counts must not be summed. A final 56-test ProjectSettings/Metrics integration
  run passed after lazy loading the dashboard. Typecheck and scoped ESLint passed.
- Production build passed. The final renderer build puts Metrics in a 16.41 kB lazy chunk; the
  main chunk is 475.29 kB, below the existing 500 kB warning threshold.
- Browser: actual Metrics components with synthetic data, default current UTC month, November 1–30
  filtering without changing KPIs, readable date ticks, unavailable coverage, and responsive widths
  of 1280, 800 and 390 pixels. The temporary preview files, tab and server were removed/stopped.
- Agent lint, size limits, spec lint, index lint and whitespace checks passed; existing legacy
  spec warnings and the CLAUDE.md size advisory remain unrelated.
- App manifests identify the next local feature version as `0.9.0`; no release or installed-app update is included.

| Reviewer | Unique findings | Applied | Open |
|---|---:|---:|---:|
| backend-reviewer | 1 | 1 | 0 |
| frontend-reviewer | 2 | 2 | 0 |
| software-architect | 1 | 1 | 0 |
| security-specialist | 0 | 0 | 0 |
| qa-specialist | 0 | 0 | 0 |

The fixed findings were strict calendar validation at IPC entry, rejected-request recovery,
unavailable coverage distinct from zero, and the 366-bucket cap for the unfiltered trend.
One limited re-review of corrected hunks returned no remaining findings. QA accepted the amended
metrics scenarios, including S12. This evidence applies only to the refinement, not a new full-suite run.
