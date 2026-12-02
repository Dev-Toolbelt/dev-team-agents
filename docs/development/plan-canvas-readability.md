**Status:** Implemented — 2026-12-02 on `codex/canvas-readability`; scoped checks, review fixes and local Canvas validation completed. Changes are uncommitted in the isolated worktree.

## Plan — Canvas readability and trace detail

### Context
The Canvas outline loses the status and provider identity already present on graph cards, card metadata can wrap the duration, turn frames say only `Prompt`, and review spans expose only a finding count. The approved change makes those states scannable without inventing missing trace data.

### Scope
**In scope:**
- Searchable outline with the same provider, status, role and origin cues as the graph.
- A single-line card footer whose duration, tokens and finding count do not wrap.
- Bounded, redacted prompt excerpts and structured review findings in the additive graph contract.
- Explicit finding dispositions: `open`, `resolved`, `deferred`, `not_done`, and `unknown`; legacy or invalid detail remains count-only and is also presented as status unavailable rather than assigned a more specific disposition.
- Backward-compatible rendering for older traces and CLIs.

**Out of scope:**
- Canvas writes, new node actions, graph topology changes, or storing full prompts/reports.
- Inferring a prompt origin or finding disposition from absence or free-form prose.

### Approach
Keep schema 1 additive. The CLI remains the trust boundary: it redacts and caps prompt/finding text before writing the machine-local trace or returning the graph. The renderer consumes typed optional fields, retains count-only fallbacks, and uses existing Canvas tokens and icon maps rather than introducing a second status language.

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Amend the Canvas and trace contracts and ADR-0063 | `docs/specs/`, `docs/development/adrs/` | Medium | --- |
| 2 | Capture and emit bounded prompt/finding detail for every provider | `skills/shared/review-result/`, `scripts/lib/devteam/` | High | A |
| 3 | Add outline identity/search, finding lists and a non-wrapping footer | `app/src/shared/`, `app/src/cli/`, `app/src/renderer/` | High | A |
| 4 | Add provider-parity and renderer tests | `tests/`, `app/test/` | Medium | B |
| 5 | Update public/contributor docs and run scoped checks | README files, `CLAUDE.md`, focused checks | Low | --- |
| 6 | Run scoped review, apply in-scope findings and validate Canvas visually | changed files and Canvas preview | Medium | --- |

### Risks & Dependencies
- **Risk:** structured review detail affects every provider. **Mitigation:** keep `<!-- review-result: findings=N -->` unchanged and test each provider in `ALL_PROVIDERS`.
- **Risk:** prompt or finding text leaks sensitive data. **Mitigation:** redact before truncation and persistence; render plain text only.
- **Risk:** older traces have counts only. **Mitigation:** show `details unavailable` rather than infer detail or resolution.
- **Depends on:** ADR-0014 additive JSON compatibility and ADR-0063's CLI-owned graph boundary.

### Definition of Done
- [x] Outline search preserves matching ancestors and keyboard tree semantics.
- [x] Session/provider and item/status cues match Canvas cards and frames without relying on color alone.
- [x] Duration, tokens and finding count remain on one line; lower-priority text truncates first.
- [x] Findings are grouped by explicit disposition and retain canonical severity.
- [x] Turn labels show a redacted prompt excerpt and an evidenced origin icon, with an unknown fallback.
- [x] Provider parity, parser, renderer, type-check and focused tests pass.
- [x] Scoped review and visual validation complete.


### Validation evidence
- Python: 15 focused protocol/trace/graph checks and 9 last-output regression checks passed; provider render dry-runs passed for every supported provider.
- App: Canvas model 32/32 and graph contract 24/24 passed. Renderer run passed 36/37; the cold lazy-import readiness query kept its assertion and gained a bounded five-second wait, then the failed S1 passed in isolation. This covers all 37 renderer cases after the fix.
- Final full app typecheck, scoped ESLint, agent-lint, size-limits, canonical-facts, index-lint and diff-check passed. The orphan scan made no unrelated changes.
- Backend review fixed large stored-list loss; security review fixed quoted/detail-only marker spoofing; both capped re-reviews returned zero findings. Frontend review fixed search beneath collapsed ancestors and confirmed the regression test. Architecture conformance and QA completed.
- Local browser checks used the real Canvas with a deterministic bridge: provider/status/origin identity, prompt excerpt, finding groups, empty search, duration nowrap, and collapsed-search restoration passed. Explicit unknown disposition was verified by the renderer test; a final browser reconnection timed out.
- No commit, push, merge, app packaging or installed-app update was performed.
