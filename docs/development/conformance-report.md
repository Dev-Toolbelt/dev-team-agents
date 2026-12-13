## Conformance Report — Project cost metrics / 2026-12-02

> 🗂️ Historical snapshot (2026-12-02). For current behavior see [the project cost metrics specification](../specs/project-cost-metrics.md) and [its contract](../specs/project-cost-metrics-contract.md).

### Summary

The implemented pricing, provider capture, snapshot, aggregation, Canvas and Metrics boundaries
conform to ADR-0088 and scenarios S1-S11. No architecture deviation remains in this source pass.
The implementation and focused verification gates are complete in the isolated worktree.
QA accepted S1–S11 for the base feature; evidence and the limited security re-review disposition are recorded in
`plan-project-cost-metrics.md`. Changes remain isolated on the feature branch and are not merged.

### Deviations

| File / Area | Deviation | Severity | Action |
|---|---|---|---|
| None. | --- | --- | --- |

### Tech Debt Tracked

| Item | Introduced | Owner | Target |
|---|---|---|---|
| None. | --- | --- | --- |

### Conformant Areas

- [CONFORMANT] Claude Code, Codex and OpenCode produce provider-neutral, model-qualified usage
  segments; duplicates and cumulative counters follow provider-specific rules before normalization.
- [CONFORMANT] New spans freeze validated local `models.dev` list rates per usage segment. Legacy
  reads use the current local catalog without mutating history, and no source rate is hard-coded or
  guessed.
- [CONFORMANT] Invalid, over-limit or truncated usage is marked incomplete. It makes Canvas usage
  incomplete and excludes the token count from completed averages/percentiles rather than treating a
  partial count as known.
- [CONFORMANT] Cost arithmetic stays decimal through the CLI. Unknown and partial categories never
  become exact zero; negative cache deltas remain representable without allowing negative ordinary
  costs.
- [CONFORMANT] Completed-only token and fully priced cost populations drive averages and nearest-rank
  p50/p90. All recorded statuses drive totals, status rows, provider/model distributions and agent
  rows. Top 5 contains only fully priced completed activities with deterministic ties.
- [CONFORMANT] Canvas graph data carries own, subtree, turn and session cost separately. The renderer
  has distinct own and descendant-inclusive labels, with the main node showing the session subtotal.
- [CONFORMANT] Project Metrics is the first/default project tab. Its read remains CLI-only and a
  metrics failure does not block the other project tabs.
- [CONFORMANT] Oversized trace exclusion is bounded and explicit in the CLI contract; it lowers total
  cost certainty. The desktop projection carries the exclusion count and shows a visible
  incomplete-history warning.
- [CONFORMANT] Graph model-cost rows are defensively bounded and validated before rendering.
- [CONFORMANT] Desktop app manifests and observable release documentation agree on version `0.8.0`.

### Explicit review closure

The later user-requested review reproduced and corrected replayed OpenCode completion changing captured prices and over-cap traces producing inconsistent populations. Architecture re-review executed both regressions and confirmed both resolved. Resource boundaries, nullable overflow totals, optional OpenCode counters and fractional token averages are documented in the contract and covered by focused tests.


## Dashboard refinement conformance — 2026-12-03

The refinement on `codex/improve-project-metrics` conforms to the additive contract in ADR-0088
and the amended metrics scenarios including S12. Range filtering affects only the trend; the CLI
retains ownership of aggregation, canonical-agent classification and bounded output. The existing
`agents` projection is retained for compatibility. Unavailable data is never represented as zero.

Backend, frontend, security, architecture and QA reviews completed. All four unique findings were
applied; the limited corrected-hunk re-review has no open findings. Focused automated and browser
evidence is recorded in [the implementation plan](plan-project-cost-metrics.md#refinement-verification--2026-12-03).
The historical report above remains unchanged. Integration does not constitute a release or installed-app update.

## Notification sound and Windows banner conformance — 2026-12-12

The implementation conforms to ADR-0017's native-notification ownership and the 2026-12-12 sound
amendment, and to ADR-0027's amended unsigned-beta disclosure boundary. No architecture deviation
or new technical debt was found in the scoped delta.

- [CONFORMANT] The main process remains the only native-notification owner. Windows Toast XML uses
  `Notification.IM`; macOS uses `Ping`; other platforms keep their default behavior.
- [CONFORMANT] Windows XML escapes title, body and the localized dismiss label, removes invalid XML
  control characters, and represents critical notices as reminders with a system dismiss action.
- [CONFORMANT] Pause and backlog behavior remain in `NotificationCenter`: paused records never call
  the native presenter, and a backlog summary calls it once.
- [CONFORMANT] Native click and close listeners are unchanged, so notification routing and live
  object retention continue to follow ADR-0078.
- [CONFORMANT] The Windows renderer alone suppresses the in-app unsigned banner. `CODE_SIGNED`, the
  packaged-build log, About, updater guard, SmartScreen guidance and release verification remain
  intact; the macOS warning remains visible.
- [CONFORMANT] Focused tests cover platform selection, XML safety, critical persistence and the
  Windows/macOS renderer split. Audible behavior remains a packaged-build manual check, as native
  sound output is controlled by operating-system notification, volume and focus settings.
