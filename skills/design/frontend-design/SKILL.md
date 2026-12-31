---
name: frontend-design
description: Distinctive, production-grade frontend interfaces.
---

# Frontend Design

Adapted from Anthropic's `frontend-design` skill (Apache-2.0, see `LICENSE`); changed by this project.

## What Decides the Look

A higher source is followed as written; taste fills only what it leaves open.

1. The user's words, and a visual reference the task says to match.
2. The project's design system, brand guide, approved layout direction and platform guidelines (iOS, Android).
3. The existing UI of the product.
4. The client's subject, content and audience.
5. General taste: this skill, the reference library (`.dev-team-agents/skills/design/visual-reference-library/SKILL.md`) and any third-party design skill. When they disagree, this skill wins.

## When to Invent

Invent a direction only for a new surface that sources 1 to 3 leave open. Otherwise match what is there: no new font, color, radius, shadow or motion style. Report a gap instead of filling it.

On screens people work in (dashboards, admin, settings, forms, tools), familiarity comes first: standard controls and layouts, one family or the system font when it serves, identity carried by tokens and detail.

## Finding the Identity

Before code, write one line each: the subject, the audience, the page's one job, and the real material (photos, figures, names, the words the client uses).

Then state the direction: palette, type, layout and the one thing a visitor should remember. Each choice names the client fact it comes from.

**Competitor test:** when the direction or a headline would work unchanged for a competitor, rework it. When the input is too thin to pass, say what is missing; never invent a fact.

## Default Habits

These usually mean nothing was decided. Keep one only when sources 1 to 4 call for it:

- warm cream with a serif and a clay accent; near-black with one neon accent; purple-to-blue gradient; hairline newspaper columns
- a centred hero over three equal icon cards; a big number with a small label; a small label above every heading; one word of a headline in another color
- the same entrance on every section; a typeface picked by habit (Inter, Roboto, Space Grotesk)

Swapping a habit for its opposite decides nothing either. A list of banned looks is not a direction.

## Craft on a New Surface

Commit to one clear direction, bold or quiet. Pair a characterful display face with a readable body face. Let one color lead and accents be sharp, all as CSS variables. Compose with intent: asymmetry, scale, space or density when the content asks. Add depth or texture when the direction calls for it. Prefer one well-made moment of motion to many small ones. Match the code's effort to the direction.

Never traded for looks: contrast, visible focus, reduced motion, touch targets, performance budget, real copy.

## Before Done

For a new or restyled surface: look at it rendered at phone and desktop widths when the runtime can, otherwise report `not rendered`. Run the competitor test on the page and fix what fails.
