---
spec: [feature].md # the business spec this flow serves
prototype: [feature]/[YYYY-MM-DD] # the single canonical prototype version; bumping it resets every state below to draft (doc-flow § Canonical Version)
---

<!--
CANONICAL DESIGN FLOW FORMAT. Installed at .dev-team-agents/templates/design-flow-template.md —
use that path when referencing this file from an agent, skill, or command; a bare
`templates/…` path resolves only inside the dev-team-agents repository.
Written by ui-ux-designer at the `design-flows` doc (docs/design/flows/<feature>.md in the gated
layout), stage 4 of .dev-team-agents/skills/shared/doc-flow/SKILL.md. Visual values are token names from
docs/design/tokens.json, never raw values. Every state PNG listed must be `approved` before a
frontend task on this feature is ready.
The frontmatter `prototype:` is the only place a prototype version is named; no other document
states one, they link this flow (doc-flow § Canonical Version, § Design Consumption).
Slugs: the feature slug is the spec filename = flow filename = prototype folder = screens folder
name; screen and state slugs are kebab-case.
-->

# Flow — [Feature Name]

## Screen: [Screen Name]

**Screen ID:** `[feature]/[screen]`
**Route:** `[/path/:param]`
**Prototype:** `docs/design/prototypes/<pin>/[file]?screen=[screen]&state=[state]` (`<pin>` is the frontmatter `prototype:` value)
**Covers:** [feature]#S1, [feature]#S2

### States
| State | Trigger | Frame / PNG | Status |
|---|---|---|---|
| loading | [what puts the screen here] | `docs/design/screens/[feature]/[screen]--loading.png` | draft |
| empty | [trigger] | `docs/design/screens/[feature]/[screen]--empty.png` | draft |
| error | [trigger] | `docs/design/screens/[feature]/[screen]--error.png` | draft |
| forbidden | [trigger] | `docs/design/screens/[feature]/[screen]--forbidden.png` | draft |
| [feature-specific] | [trigger] | `docs/design/screens/[feature]/[screen]--[state].png` | draft |

[Status is `draft` or `approved` (the user approved the PNG). Every state is reachable via `?screen=<screen>&state=<state>`. PNGs are named `[screen]--[state].png`, optionally `[screen]--[state]@[breakpoint].png` where `[breakpoint]` is a breakpoint token name.]

### Elements
| Element | Component | Permission | Action → API | Success | Error key → copy |
|---|---|---|---|---|---|
| [button / field / link] | [design-system component inventory entry] | [permission, or "public"] | [`METHOD /path` from api-contracts, or "none"] | [what the user sees next] | [`error.key` → "[user-facing copy]"] |

### Navigation
| From | Event | To |
|---|---|---|
| [this screen] | [event] | [screen or route] |

### Refresh Policy
[When the data on this screen reloads: on mount, on focus, polling interval, after which mutations.]

[Repeat one `## Screen:` section per screen in the feature.]

### Amendment Log
<!-- Empty until the first change after approval; creating this document is not logged.
One line per change: `- YYYY-MM-DD | agent | what changed | why` — the reason is mandatory
(.dev-team-agents/skills/shared/spec-gate/SKILL.md § Living Spec — Amendment Protocol). -->
