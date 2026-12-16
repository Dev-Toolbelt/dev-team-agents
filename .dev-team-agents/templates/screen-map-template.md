<!--
CANONICAL SCREEN MAP FORMAT. Installed at .dev-team-agents/templates/screen-map-template.md —
use that path when referencing this file from an agent, skill, or command; a bare
`templates/…` path resolves only inside the dev-team-agents repository.
Written by ui-ux-designer at the `design-map` doc (docs/design/screen-map.md in the gated
layout), stage 2b of .dev-team-agents/skills/shared/doc-flow/SKILL.md. Link, never copy: this map never states a
prototype version, a screen count or a sprint order — the flow owns the pin
(docs/design/flows/<feature>.md), the backlog owns order. Screen IDs are `<feature>/<screen>`,
kebab-case; `<feature>` is the spec filename = flow filename = prototype and screens folder name.
-->

# Screen Map — [Product Name]

## Roles
| Role | Description | Entry point(s) |
|---|---|---|
| [role] | [who this is and what they do] | [entry point] |

## Entry Points
| Entry point | Role(s) | Lands on (screen ID) |
|---|---|---|
| [login / deep link / invite] | [role] | `[feature]/[screen]` |

## Global Navigation
| Element (tab / menu / shortcut) | Role(s) | Goes to (screen ID) |
|---|---|---|
| [element] | [role] | `[feature]/[screen]` |

## Screen Inventory
| Screen ID | Route | Role(s) | Flow |
|---|---|---|---|
| `[feature]/[screen]` | `[/path/:param]` | [role] | `docs/design/flows/[feature].md` |

## Journeys

### J1 — [Journey name]
**Role:** [role]
1. [step] — `[feature]/[screen]`
2. [step] — `[feature]/[screen]`

[Repeat one `### J<n>` per cross-feature journey.]

## Gaps
| ID | Gap | Affected screen IDs | Status | Closed by |
|---|---|---|---|---|
| G1 | [missing or undecided screen, state or link] | `[feature]/[screen]` | open | [source file / amendment, once closed] |

[IDs are stable: never renumbered or reused. Status is `open` or `closed`. An open gap on a screen a task lists makes that task not ready (doc-flow § Definition of Ready). Accepting a gap at stage 2b: doc-flow § Definition of Ready → Accepting an open gap.]

### Amendment Log
<!-- Empty until the first change after approval; creating this document is not logged.
One line per change: `- YYYY-MM-DD | agent | what changed | why` — the reason is mandatory
(.dev-team-agents/skills/shared/spec-gate/SKILL.md § Living Spec — Amendment Protocol). -->
