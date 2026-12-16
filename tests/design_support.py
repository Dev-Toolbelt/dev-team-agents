"""A gated project with design artifacts (ADR-0117), shared by the spec-lint and `devteam design slice` tests.

Two prototype versions exist for the `checkout` feature; its flow pins the older one. The screen map has
one open gap on `checkout/pay` and one closed gap on `checkout/receipt`. TASK-001 lists `checkout/pay`,
TASK-002 lists `checkout/receipt`, TASK-003 lists none. An owner doc names the version the flow does not pin.
"""

import json

PROJECT = {"schema": 1, "project_id": "8f14e45f-ea0c-4c2b-9c1f-2b1f9a7d3e10", "context_paths": ["docs"],
           "docs_layout": "gated"}

SPEC = """---
status: approved
touches: [backend, frontend]
depends_on: []
---

## Spec — Checkout

### Acceptance Criteria

**Scenario S1: pays with a valid card**
- Given a cart
- When the user pays
- Then the order is placed
"""

SPRINT = """# Sprint 1 — Checkout

### TASK-001 — Pay
**Spec**: `docs/specs/checkout.md`
**Covers**: S1
**Screens**: checkout/pay
**Status**: [ ] Pending

### TASK-002 — Receipt
**Spec**: `docs/specs/checkout.md`
**Covers**: S1
**Screens**: checkout/receipt
**Status**: [ ] Pending

### TASK-003 — Plumbing
**Spec**: `docs/specs/checkout.md`
**Covers**: S1
**Screens**: none — backend only, no UI change
**Status**: [ ] Pending
"""

FLOW = """---
spec: checkout.md
prototype: {pin}
---

<!--
## Screen: Ghost
**Screen ID:** `checkout/ghost`
-->

# Flow — Checkout

## Screen: Pay

**Screen ID:** `checkout/pay`
**Route:** `/pay`
**Prototype:** `docs/design/prototypes/<pin>/checkout.html?screen=pay&state=loading`

### States
| State | Trigger | Frame / PNG | Status |
|---|---|---|---|
| loading | submit | `docs/design/screens/checkout/pay--loading.png` | approved |
| error | refused | `docs/design/screens/checkout/pay--error.png` | approved |

### Elements
| Element | Component | Permission | Action → API | Success | Error key → copy |
|---|---|---|---|---|---|
| pay button | Button | public | none | receipt | none |
| card field | TextField | public | none | none | none |
| other button | Button | public | none | none | none |

## Screen: Receipt

**Screen ID:** `checkout/receipt`
**Route:** `/receipt`

### States
| State | Trigger | Frame / PNG | Status |
|---|---|---|---|
| ready | paid | `docs/design/screens/checkout/receipt--ready.png` | approved |

### Amendment Log
- 2026-12-01 | ui-ux-designer | pinned | initial
"""

MAP = """# Screen Map — Shop

## Screen Inventory
| Screen ID | Route | Role(s) | Flow |
|---|---|---|---|
| `checkout/pay` | `/pay` | buyer | `docs/design/flows/checkout.md` |
| `checkout/receipt` | `/receipt` | buyer | `docs/design/flows/checkout.md` |

## Gaps
| ID | Gap | Affected screen IDs | Status | Closed by |
|---|---|---|---|---|
| G1 | no declined-card state | `checkout/pay` | open | |
| G2 | receipt print layout | `checkout/receipt` | closed | amendment |
"""

DESIGN_SYSTEM = "# Design system\n\nBuilt from `docs/design/prototypes/checkout/2026-12-01/checkout.html`.\n"
DESIGN_SYSTEM_CLEAN = "# Design system\n\nBuilt from `docs/design/prototypes/checkout/2026-11-01/checkout.html`.\n"


def build(write, pin="checkout/2026-11-01", drift=True, orphan=True, gap=True):
    """Write the project through ``write(rel, text)``. ``drift`` names the non-pinned version in an owner doc."""
    write(".dev-team-agents/project.json", json.dumps(PROJECT))
    write("docs/specs/checkout.md", SPEC)
    write("docs/backlog/sprints/pay-sprint-1.md", SPRINT)
    write("docs/design/flows/checkout.md", FLOW.format(pin=pin))
    for version in ("2026-11-01", "2026-12-01"):
        write("docs/design/prototypes/checkout/{}/checkout.html".format(version), "<html></html>")
    for png in ("pay--loading", "pay--error", "receipt--ready"):
        write("docs/design/screens/checkout/{}.png".format(png), "png")
    write("docs/design/screen-map.md", MAP if gap else MAP.replace("| open |", "| closed |"))
    write("docs/design/design-system.md", DESIGN_SYSTEM if drift else DESIGN_SYSTEM_CLEAN)
    if orphan:
        write("docs/design/prototypes/ghost/2026-01-01/index.html", "<html></html>")
        write("docs/design/screens/phantom/home--ready.png", "png")
