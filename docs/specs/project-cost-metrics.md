---
status: approved
touches: [backend, frontend]
depends_on: [execution-trace, optimization-loop, canvas-view]
ai: false
---

## Spec — Project token and cost metrics

### User Story

As a project owner, I want token use and estimated model cost at each work granularity and for the whole
project, so that I can understand where local agent work consumes resources.

### Context

The execution trace already records provider token use per activity. This feature makes those figures
economically useful while distinguishing public API-list estimates from actual billing.

### Links

- **PRD rules**: none — development layout, direct approved request
- **Contract**: `docs/specs/project-cost-metrics-contract.md`
- **Flow**: none — the approved layout is captured by the scenarios below

### Acceptance Criteria

**Scenario S1: cost follows the Canvas hierarchy**
- Given an activity whose model usage is priced
- When the Canvas renders its activity, turn/group and session
- Then each level shows its own estimated USD cost and descendant-inclusive cost where tokens already aggregate
- And partial, unknown and legacy-current-catalog estimates remain visibly distinct from exact snapshots

**Scenario S2: multiple models and categories are priced precisely**
- Given one activity used multiple provider/model combinations and input, output, cache-read or cache-write tokens
- When its list-price estimate is calculated
- Then each request segment uses its effective rate and context tier, decimal arithmetic is used before display rounding, and the activity sums every segment once

**Scenario S3: price history remains stable**
- Given a newly settled activity and a later catalog price change
- When its cost is read again
- Then its captured rate snapshot produces the same historical estimate
- And a legacy activity is not rewritten and is identified as estimated from the current catalog

**Scenario S4: Metrics is the first project view**
- Given a user opens a bound project's settings screen
- When the project view appears
- Then Metrics is the first and selected tab and its failure does not block the other project tabs

**Scenario S5: project KPIs use explicit populations**
- Given completed, failed, cancelled, interrupted and running activities
- When project KPIs are calculated
- Then average tokens uses completed activities with known usage, average cost uses completed fully priced activities, and each average exposes its denominator/coverage
- And total tokens and known estimated cost include every status with recorded consumption

**Scenario S6: expensive completed work is ranked honestly**
- Given fully priced, partially priced and unpriced completed activities
- When the Top 5 is produced
- Then only fully priced completed activities are ranked by cost descending with deterministic ties
- And the dashboard reports how many completed activities were excluded from ranking

**Scenario S7: agent use is attributable**
- Given project activities from configured agents and provider built-ins
- When the agent table is shown
- Then each identity remains distinct and reports invocations, sessions, tokens, estimated cost, completed average and coverage

**Scenario S8: approved explanatory metrics are available**
- Given sufficient recorded history
- When Metrics renders
- Then it shows adaptive token/cost trend buckets, failed/interrupted cost, provider/model distribution, cache savings, and p50/p90 tokens and cost
- And insufficient or partially priced samples show coverage instead of invented values

**Scenario S9: costs are described as estimates**
- Given any cost surface
- When a user inspects it
- Then it identifies USD API list rates, price source/date and the fact that subscriptions, credits, discounts and negotiated prices may differ

**Scenario S10: history, privacy and refresh remain local**
- Given old local traces and current activity
- When the dashboard loads or is refreshed
- Then it aggregates all available project traces locally without network access or off-machine telemetry
- And a trace rejected by a documented safety limit lowers visible trace coverage and total-cost certainty instead of disappearing silently
- And the Canvas continues its existing retention toggle and graph refresh behavior

**Scenario S11: older runtimes degrade safely**
- Given an older CLI or trace without the additive cost fields
- When the current app reads it
- Then the app shows unsupported, legacy or unavailable states and never labels missing cost as zero

### Out of Scope

- Invoice, subscription, credit, promotion or negotiated-price reconciliation.
- Currency conversion, cross-project comparison, export or remote analytics.
- Rewriting legacy trace files during a read.
- Main-session model usage that the execution trace does not capture.

### Dependencies

- **Depends on**: `execution-trace.md`, `optimization-loop.md`, `canvas-view.md`
- **Blocks**: none

### Amendment Log

- 2026-12-02 | software-architect | Created from the approved project cost metrics plan | User approved the full metric set and denominator rules
- 2026-12-02 | software-architect | Made safety-limit exclusions an explicit coverage state | Conformance review of the bounded local-history read
