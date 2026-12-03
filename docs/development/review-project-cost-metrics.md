# Project cost metrics — review result

Date: 2026-12-02. Branch: `codex/project-cost-metrics`. Reviewed the complete local implementation against base `fe3366e`, including new files.

## Findings and dispositions

| Finding | Severity | Disposition | Verification |
|---|---|---|---|
| Absent optional OpenCode counters marked normal usage incomplete | BLOCKING | Resolved | Native plugin tests cover absent and invalid counters |
| Per-segment category sums exceeded safe integer range | SUGGESTION | Resolved | Shared usage validation rejects unsafe sums before pricing |
| Codex invalid-only counter lost incomplete sentinel | SUGGESTION | Resolved | Capture/settle regression retains unknown usage |
| Derived totals exceeded safe integer range | SUGGESTION | Resolved | Nullable metric counts; Canvas unavailable state; partial monetary coverage |
| Claude message state and individual line reads were not bounded early | SUGGESTION | Resolved | 1,001-message and byte-cap regressions |
| Over-cap trace accepted differently by Canvas and insights | SUGGESTION | Resolved | Both readers reject; insights reports span_limit and coverage |
| Price-tier loops were not bounded per model | SUGGESTION | Resolved | More than 64 tiers rejected before iteration |
| Duplicate OpenCode completion changed historical snapshot | BLOCKING | Resolved | Capture, change catalog, replay completion preserves snapshot and cost |
| Fractional token averages rendered unavailable | SUGGESTION | Resolved | Parser and renderer display 1.5 while counts remain integer-validated |

## Review outcome

- Backend: five findings raised including three corrected during the first pass; final limited re-review clean.
- Frontend: zero findings; 114 focused tests passed in its review.
- Security: three findings; all resolved in the limited re-review.
- Architecture: two findings; both resolved in the limited re-review.
- QA: one finding; resolved with 12 parser/renderer tests in the limited re-review.
- Two findings (Claude bounds and over-cap traces) overlap between reviewers. There are nine unique findings, all applied, none left open.

Review loop: clean after two rounds. No third review round was run.

## Verification

- The affected Python suite ran 182 cases, including the native OpenCode plugin contract. Two old graph-cap expectations were updated to the reviewed reject-invalid-trace contract; all four graph-cap regressions then passed.
- App verification covered 116 distinct cases across metrics parser/UI, project settings, graph contracts and Canvas; the changed parser/UI and graph/Canvas sets passed after the fixes.
- Typecheck, scoped ESLint, production build, agent lint, spec lint and diff checks passed. Size lint passed with its existing advisory for CLAUDE.md.
- No full repository suite was run. Browser validation of Metrics and Canvas from this session remained applicable; fractional display was validated through the actual renderer tests.
- Local commits only; no push, merge, shared infrastructure change or remote publication.
