# Adapter Template

Copy this skeleton into `skills/integrations/<tracker>/SKILL.md` and fill every "How in <tool>" cell.
Keep the sections in this order and the rows as listed: they mirror
`.dev-team-agents/skills/shared/tracker-protocol/SKILL.md`. Write `not supported: <fallback>` in a cell the
tool cannot do, and list it again under Capabilities/gaps. Never change a protocol rule here; add tool detail only.

```markdown
---
name: <tracker>
description: <Tool> adapter for the tracker protocol — <one-line scope>.
---

# <Tool>

Adapter for `.dev-team-agents/skills/shared/tracker-protocol/SKILL.md`. That skill defines the entities,
statuses, events, conventions and consent; this one says how they work in <Tool>.

## Detection & pre-flight

| Check | How in <Tool> |
|---|---|
| Active when `BACKLOG_LOCATION` is | |
| Key forms recognized in a request (only while active) | |
| Tool or connection present | |
| Signed in (never read or print a token) | |
| Signed-in identity (author check for markers and signals) | |
| Project or repository reachable, with write access | |
| Visibility (private to the team, or wider) | |
| Per-project identifiers and where they persist | Backlog index `## Tracker` section; no config key |
| Failure message and manual fix | |

## Entity mapping

| Protocol entity | How in <Tool> |
|---|---|
| Epic | |
| Sprint | |
| Task | |
| Task of type `bug` | |
| Task → Epic link | |
| Task → Sprint link | |

## Field mapping

| Field | How in <Tool> |
|---|---|
| Task `key` | |
| Task `title` | |
| Task `type` | |
| Task `area` | |
| Task `priority` | |
| Task `sprint` | |
| Task `epic` | |
| Task `status` | |
| Task `depends_on` | |
| Task `spec` | |
| Task `assignee` | |
| Sprint `name` | |
| Sprint `goal` | |
| Sprint `started` / `finished` | |
| Epic `name` / `goal` | |
| Epic `spec` | |
| Identity marker (local id, searched before create; hit reused only when authored by the signed-in user) | |

## Status mapping

| Status | Set it | Read it |
|---|---|---|
| `todo` | | |
| `in_progress` | | |
| `in_review` | | |
| `blocked` | | |
| `done` | | |
| `cancelled` | | |

## Event implementation

| Event | How in <Tool> | Remote writes (each confirmed) |
|---|---|---|
| `plan` | | |
| `start` | | |
| `open_pr` | | |
| `review` | | |
| `qa` | | |
| `done` | | |
| `block` / `cancel` | | |
| `close_sprint` | | |
| `security_finding` | | |
| Reconcile (`/devteam:sprint` Step 2) | | none: read only |

### Reconciliation

One row per reconcile signal; the protocol's § Local Mirror table decides the local result.

| Signal | How read in <Tool> |
|---|---|
| Closed as completed, and its close time | |
| Closed as not planned or duplicate | |
| Blocked marker | |
| Start evidence (signed-in user or project member only) | |
| PR evidence (branch of the project's own repository only) | |
| `Refs <key>` commit on the sprint branch | |

## Key format & branch slug

| Item | How in <Tool> |
|---|---|
| Key shape | |
| `{key-slug}` in the branch name (lowercase, protocol § Conventions validation) | |
| Branch example (`{type}/{key-slug}-{short-description}`) | |
| `Closes <key>` / `Refs <key>` form the tool recognizes | |

## Capabilities/gaps

| Gap | Fallback |
|---|---|
| | |

## Setup

| Item to provision | How in <Tool> | Confirmed on its own |
|---|---|---|
| | | yes |
```
