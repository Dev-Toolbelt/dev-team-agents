---
name: design-system-audit
description: Design system audit — visual patterns, consistency; Design/Consultive.
disable-model-invocation: true
---

# Design System Audit

## Purpose

Before creating or modifying any UI, understand the existing visual language of the project. This audit produces a snapshot of the current design state that guides all subsequent UI work.

---

## Step 1 — Detect Existing Design System

Look for:

```
# Config files
tailwind.config.js / tailwind.config.ts
theme.js / tokens.js
design-tokens.json
_variables.scss / variables.css
styles/theme.*

# Component libraries in package.json
"@mui/material", "@chakra-ui/react", "antd", "shadcn", 
"mantine", "headlessui", "radix-ui", "bootstrap",
"daisyui", "flowbite", "primevue", "vuetify"

# Design files referenced in README
Figma links, Zeplin links, Storybook URL

# Existing component directory
src/components/ui/
src/components/base/
src/design-system/
```

---

## Step 2 — Audit Existing Patterns

Read 10–15 components/pages and extract the actual patterns in use:

### Color Palette
```
Primary:    [color value]   usage: CTAs, links
Secondary:  [color value]   usage: secondary actions
Neutral:    [scale]         usage: text, borders, backgrounds
Semantic:   success/warning/error/info [values]
```

### Typography
```
Font family: [name]
Scale: xs / sm / base / lg / xl / 2xl / ...
Weight usage: regular for body, semibold for headings, bold for CTAs
Line height: [value]
```

### Spacing System
```
Base unit: [4px / 8px / etc.]
Scale: [values used]
Pattern: [consistent use of spacing or chaotic?]
```

### Component Inventory
```
Buttons: [variants in use — primary, secondary, ghost, danger]
Inputs: [types — text, select, checkbox, radio]
Cards: [structure — has shadow? border? padding?]
Navigation: [top nav, sidebar, breadcrumbs]
Modals / Drawers: [exists? consistent behavior?]
Tables: [used? responsive?]
Feedback: [toast/snackbar, alerts, empty states, loading states]
```

### Responsiveness
```
Breakpoints: [values if defined]
Approach: [mobile-first or desktop-first]
Observed: [consistent or inconsistent across pages?]
```

---

## Step 3 — Identify Gaps and Inconsistencies

Document explicitly:

```
CONSISTENT: [list of patterns used uniformly]
INCONSISTENT: [list of patterns with multiple competing implementations]
MISSING: [patterns needed but not present — e.g., empty states, error states]
PROBLEMATIC: [accessibility issues, low contrast, missing focus states]
```

---

## Step 4 — Produce Design Context Document

This document is capped at 80 lines — see `.dev-team-agents/skills/shared/docs-sync/SKILL.md` § `design-system` for the enforced schema. Condense to that schema (`UI Library / Color Tokens / Typography Scale / Component Inventory / Spacing Scale / Visual Direction`, plus the optional `Motion` of § Motion below); do not emit every sub-section below verbatim on a mature project. In the **gated** layout (`.dev-team-agents/skills/shared/doc-flow/SKILL.md` § Doc Layout) the values go to the `design-tokens` doc (`docs/design/tokens.json`, W3C Design Tokens) and `design-system.md` keeps only usage rules that reference token names plus the component inventory.

When in **Design Mode** (pre-build), generate `docs/design/design-system.md`:

```markdown
# Design System — [Project Name]

## Status
[From scratch / Extending [library] / Audited existing]

## Color Tokens
| Token | Value | Usage |
|-------|-------|-------|
| --color-primary | #... | CTAs, links |
| --color-text | #... | Body text |

## Typography
| Style | Size | Weight | Usage |
|-------|------|--------|-------|
| Heading 1 | 2rem | 700 | Page titles |

## Spacing
Base: 4px. Scale: 4, 8, 12, 16, 24, 32, 48, 64px

## Motion
[optional — see § Design System Creation → Motion; omit when the project has no motion]

## Components
[component list with variants · prototype selector → app component (gated)]

## Patterns to Follow
[what to do]

## Patterns to Avoid
[what not to do — deviations, deprecated patterns]
```

---

## UX Principles Applied in Consultive Mode

When working alongside the `frontend-developer`, validate new UI against:

1. **Consistency** — Does this match the existing visual language?
2. **Hierarchy** — Is the most important element visually dominant?
3. **Feedback** — Does every user action produce visible feedback?
4. **Error recovery** — Are errors human-readable? Is there a clear path to recover?
5. **Accessibility** — Minimum contrast ratio 4.5:1 (text), focus states visible, keyboard navigable
6. **Mobile** — Does this work on a 375px viewport?

Suggest improvements when any of these are violated — but always check `project-context` first for existing guidelines.

---

## Design System Creation (Design Mode)

When building a design system from scratch, produce `docs/design/design-system.md` — same 80-line schema as Step 4 above (gated layout: values to `docs/design/tokens.json`, usage rules in `design-system.md`). Use the detail below to derive the values, but write only the condensed tables into the doc:

When the starting point is a brand reference image, load `.dev-team-agents/skills/design/brand-design-system/SKILL.md` — it derives these values from the image and writes the `brand-guide` doc alongside, under the split owned by `.dev-team-agents/skills/shared/docs-sync/SKILL.md` § `design-system`.

### Color System
```
Primary: [value] — CTAs, interactive elements, brand color
Secondary: [value] — secondary actions, accents
Neutral scale: 50–950 — text, borders, backgrounds
Semantic: success (#...), warning (#...), error (#...), info (#...)
```
Ensure minimum contrast ratios: 4.5:1 for text, 3:1 for UI components (WCAG 2.1 AA).

### Typography
```
Font: [name] — [why this font]
Scale: 12/14/16/18/20/24/30/36/48px
Weights: 400 (body), 500 (labels), 600 (subheadings), 700 (headings)
Line height: 1.5 (body), 1.2 (headings)
```

### Spacing System
```
Base unit: 4px
Scale: 4, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96px
```

### Motion
Optional: a project without motion leaves it out, and its absence is never reported as a gap. Existing duration and easing tokens win; extend them, never add a parallel set.

| Duration token | Range | Use |
|---|---|---|
| `--duration-fast` | 100–160ms | Feedback: press, hover, color change |
| `--duration-base` | 150–300ms | Component transitions: tooltips, popovers, dropdowns, state changes |
| `--duration-slow` | 300–500ms | Large surfaces: modals, drawers, sheets, view transitions |

Easing: `--ease-out` for entering and exiting, `--ease-in-out` for movement already on screen; curve values from the codebase, else from `.dev-team-agents/skills/third-party/emil-design-eng/SKILL.md`.

The Motion entry of the design doc holds:
- Durations and easing (token and value; gated layout: values in `design-tokens`, names here)
- Reduced motion: what each motion becomes, under the rule of `.dev-team-agents/skills/architecture/css-quality/SKILL.md`
- Coordinated motion only, one compact timeline:

| Element | Property | Start | Duration | Easing | Waits for / overlaps |
|---|---|---|---|---|---|
| [panel] | [transform] | [0ms] | [`--duration-slow`] | [`--ease-out`] | [nothing] |

### Component Inventory
Document every reusable component with:
- Variants (primary, secondary, ghost, danger, etc.)
- States (default, hover, active, disabled, loading, error)
- Sizes (sm, md, lg where applicable)
- Prototype selector *(gated)*: the class/selector the design prototype uses for it → the app component that owns it (one owner per component)

### User Flows
For each major flow: step-by-step description with screen transitions, decision points, and error paths. Write each flow to its own `docs/design/flows/<feature>.md` (the `design-flows` doc) from `.dev-team-agents/templates/design-flow-template.md` — never inside `design-system.md`.

---

## `frontend-design` Integration

Load `.dev-team-agents/skills/design/frontend-design/SKILL.md` at the start of every design session. It decides what the look is based on and when to invent; this skill owns the tokens and the components.
