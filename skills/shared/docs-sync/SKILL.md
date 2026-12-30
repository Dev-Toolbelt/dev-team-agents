---
name: docs-sync
description: Maintains docs/ — surgical patches, no duplicate content.
---

# Docs Sync

Agents call this skill after completing any task that changes project state. It patches the affected section in `docs/` — it never rewrites a whole file.

---

## Token Economy Rules

| Rule | Detail |
|------|--------|
| **Line budgets** | Each file has a hard max (see schemas below). Trim oldest or least-relevant entries when adding. `## Source References` does not count toward the budget. |
| **Tables over prose** | All structured data must be tables or bullet lists — never paragraphs. |
| **No duplicates** | If the information is in `CLAUDE.md`, do not repeat it here. |
| **No history** | Docs record current state only. Past decisions belong in git commits and ADRs. **Exception:** the `## Amendment Log` section of an owner doc (`.dev-team-agents/skills/shared/doc-flow/SKILL.md` § Amendment Log) — it is append-only and, like `## Source References`, does not count toward the line budget. |
| **Surgical patches** | Read the current file first. Replace only the changed section using Edit — never Write the whole file. |
| **Freshness marker** | Every file has `<!-- last-updated: YYYY-MM-DD -->` on line 1. Update it on every write. Line 1 is the canonical form: rewrite a date written elsewhere (`last-updated: …` lower in the file) into it. |
| **No boilerplate** | Omit sections that are empty, N/A, or unknown. |
| **One source of truth** | If two docs would say the same thing, keep it in the more specific one and link from the other. |

---

## Document Schemas

Each schema is named by its key in `scripts/lib/doc-layouts.json` (canonical); paths are shown for
the `development` layout (the default) and the `gated` layout where they differ. The `site` layout shares the `development` paths for these schemas. Resolve the actual
path with `bash .dev-team-agents/scripts/doc-path.sh <key>` — rules in
`.dev-team-agents/skills/shared/doc-flow/SKILL.md` § Doc Layout. Facts follow § Owner Rule: one owning doc each.

### `project` — `docs/project.md` — max 80 lines

```markdown
<!-- last-updated: YYYY-MM-DD -->
# Project: [name]
## What It Does
## Type & Config
PROJECT_TYPE / TESTS_REQUIRED / CICD_PLATFORM
## Active Areas
| Directory | Purpose | Last Active |
## Key Constraints
```

### `tech-stack` — `docs/development/tech-stack.md` · gated `docs/tech-stack.md` — max 60 lines

```markdown
<!-- last-updated: YYYY-MM-DD -->
# Tech Stack
| Layer | Technology | Version | Notes |
## Dev Setup
## Notable Dependencies
## Source References
```

### `architecture` — `docs/development/architecture.md` · gated `docs/architecture.md` — max 100 lines

```markdown
<!-- last-updated: YYYY-MM-DD -->
# Architecture
## System Type
## Layers | Directory | Responsibility
## Module Map | Module/Service | Purpose | Key Entry Points
## Data and Contracts
Links to the `data-model` and `api-contracts` docs — never a copy of a schema or an endpoint
## Source References
```

### `data-model` — `docs/development/database.md` · gated `docs/data-model.md` — max 150 lines

Data Model Specification, from `.dev-team-agents/templates/data-model-template.md`.

```markdown
<!-- last-updated: YYYY-MM-DD -->
# Data Model Specification
## Database Choice
## Logical Overview
## ER Diagram — [area]          (one Mermaid erDiagram per domain area)
## Data Dictionary | Table | Column | Type | Constraint | PII | Meaning
## Migration Strategy
## Indexing Guidelines
## Source References
```

### `api-contracts` — `docs/development/api-contracts.md` · gated `docs/api-contracts.md` — max 150 lines

```markdown
<!-- last-updated: YYYY-MM-DD -->
# API Contracts
## Style and Versioning
## Auth Model
## Envelopes | Response | Error
## Endpoints | Method | Path | Auth | Request | Response | Errors
## Source References
```

### `code-standards` — `docs/development/code-standards.md` · gated `docs/code-standards.md` — max 80 lines

```markdown
<!-- last-updated: YYYY-MM-DD -->
# Code Standards
## Detected Config | Tool | Config File | Key Rules
## Naming Conventions
## Patterns in Use
## Anti-Patterns (project-specific)
## Source References
```

### `backlog-readme` — `docs/backlog/README.md` — max 40 lines (development layout only)

In the gated layout the `backlog-index` doc (`docs/backlog.md`) replaces it.

```markdown
<!-- last-updated: YYYY-MM-DD -->
# Backlog
## Tracker
## Sprint Files | File | Sprint | Status
```

### `design-system` — `docs/design/design-system.md` — max 80 lines (UI projects only)

```markdown
<!-- last-updated: YYYY-MM-DD -->
# Design System
## UI Library / Color Tokens / Typography Scale / Component Inventory / Spacing Scale / Visual Direction
## Motion                        (optional)
```

**Visual Direction** (optional, at most 5 lines): what the product should feel like and why, its one memorable element, and what it avoids. Written from an approved layout direction or a brand guide; never invented to fill the section.

`Motion` exists only when the project has motion: its absence is never a gap. It counts toward the cap; its content is defined by
`.dev-team-agents/skills/design/design-system-audit/SKILL.md` § Motion.

In the **gated** layout the same file holds usage rules that reference token **names** plus the
component inventory: values live only in the `design-tokens` doc (`docs/design/tokens.json`), and
user flows in the `design-flows` doc (`docs/design/flows/<feature>.md`). Duration and easing values are tokens too:
`design-system.md` keeps reduced-motion behavior and timelines by token name. In the development layout
values stay in `design-system.md` as above.

**`design-system` and `brand-guide`.** When the project has a `brand-guide` doc (written from a brand reference image by
`.dev-team-agents/skills/design/brand-design-system/SKILL.md`), the split is fixed: `design-system` (with `design-tokens` in gated) owns
every implementable value — palette, CSS tokens, type and spacing scales; a color family's tints fit one row — and
`brand-guide` owns the reasoning (logo analysis, roles, image direction, AI image layer, voice), naming tokens and linking
here for their values. A value changes in `design-system` first; the guide never holds a copy.

**`design-system-full`** — `docs/design/design-system-full.md`, no line cap. Written by `/devteam:design-system` from a brand
image: one self-contained document (values, reasoning, AI image layer) for a project that has no `brand-guide` and
`design-system` yet. When those docs exist it is a **derived snapshot**: it opens with a dated banner naming them as the
owners (`design-tokens` in `gated`), and a value changes there first. It is a hand-off document for designers and image tools: never the always-read design doc, and implementers do not read it, so building the UI needs `/devteam:brand`. When split mode later writes `design-system` and this doc exists, ask with `AskUserQuestion`: add the snapshot banner to it, or leave it as it is.

**`layout-proposals`** — `docs/design/layout-proposals.md`, written by `/devteam:layout`: the record of the high-fidelity layout directions (source map, directions, assumptions, approval). The pages sit beside it in `layouts/`, with `layout-directions.json`; each new run archives the previous set as `-v<N>` (§ Archived Versions). The doc never holds markup or CSS.

**`site-prototype`** — written by `/devteam:prototype`: the record of the full prototype built from the approved direction (pages, field index, deviations, port notes). The pages sit beside it in `prototype/`; structure and port target per `.dev-team-agents/skills/design/site-prototype/SKILL.md`.

---

## Task Closure Rule

**This is the canonical statement of the rule. Agents reference it; they do not restate it.**

After completing any task, check whether the work delivered triggers an entry in the Update
Triggers table below. If it does, apply the surgical patch to the relevant `docs/` file. Run it
in parallel with the commit — it is part of finishing the task, not a follow-up to it.

## Document Lifecycle

**A document that no longer describes current behavior says so at its top — it is never deleted.** The wiki (`references/wiki-format.md` § Never Delete an Entry) and ADRs (`.dev-team-agents/skills/shared/adr/SKILL.md` § Status Lifecycle) carry their own markers; this covers everything else under `docs/`.

| Document | Marker, directly under the H1 |
|----------|-------------------------------|
| Plan (`docs/development/plan-*.md`, or any document carrying acceptance criteria and steps) | `**Status:** Proposed \| Approved \| In progress \| Implemented \| Superseded \| Abandoned — <evidence: commit, PR, or replacing document>`, updated when the plan's state changes |
| Superseded plan or reference document | `> ⚠️ Historical — superseded by [<file>](<link>). Current behavior is documented there.` under the status line |
| Point-in-time snapshot (audit, gap report, incident, proposal) | `> 🗂️ Historical snapshot (YYYY-MM-DD). For current behavior see [<current source>](<link>).` |

`Implemented` needs evidence that it shipped; a plan whose state cannot be established says `Unknown — <why>` rather than guessing. `scripts/index-lint.sh` warns on a `plan-*.md` without a status line.

### Archived Versions (`-v<N>`)

A command that regenerates a document set keeps the earlier set beside the new one as `-v<N>`. The command names only its set — its members, and which of them are optional — and points here; everything else is this rule.

| Point | Rule |
|-------|------|
| Never a question | An existing set is archived — never overwritten, deleted, or made the subject of an overwrite question, attended or unattended. No `## Unattended run` default overwrites it |
| Set | The members the command lists. The set is archived when any member exists; a member that does not exist is skipped. Every member takes the same N |
| N | One more than the highest `-v<N>`, by numeric value, that any member of the set already carries in its directory; `1` when none does. N is therefore free for every member, and a number left by a removed version is never reused |
| Name | `-v<N>` goes before a file's extension (`seo-guide-v2.md`, `layout-directions-v2.json`) and at the end of a directory's name (`layouts-v2/`), in the original's directory |
| When | Right before the first write to a member's path, after every check the command runs before that write has passed, plan approval included — a run that stops earlier leaves the set where it was. When a spawned agent writes the set, the command's spawn prompt tells that agent to archive it at that point and to return the archived paths; otherwise the command places its pointer there |
| Content | Moved unchanged. The one edit, on each archived Markdown doc, is the marker of the *Superseded plan or reference document* row of the table above, directly under its H1 (under its status line when it has one), linking the current doc by a path relative to the archived file. Directories and non-Markdown files get no marker. An archived doc keeps every other section, approval records included |
| Symbolic link | Checked before whether a member exists, so a dangling link counts. A member that is a symbolic link is never moved, edited or written through, because a write through it changes a file outside the set: nothing is archived or written, and the run stops and names the link — attended, the user resolves it; unattended, an Open Decision with no default. Links inside a directory member move with it unchanged |
| Report | The command's report names each archived path |

## When to Update What

Load `references/update-triggers.md` for: full trigger table (which work requires which doc), update protocol steps, and user-intent trigger patterns (convention signals, note-taking signals, approval signals).

Load `references/wiki-format.md` for: when to write wiki entries, entry format template, domain folder rules, wiki update protocol, and `wiki/README.md` format.
