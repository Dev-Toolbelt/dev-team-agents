# ADR-0138: The visual reference library ships as a skill in every bound project

**Date:** 2026-12-30  
**Status:** Accepted  
**Deciders:** project maintainer  
**Relates to:** [ADR-0047](0047-third-party-skills-are-vendored-apart-from-the-framework-s-own-and-pinned-by-commit-and-content-hash.md) (outside design references), [ADR-0111](0111-skills-load-by-a-bound-project-path-and-only-an-allowlist-is-listed-to-the-model.md) (skill path and allowlist)  
**Applies to:** `skills/design/visual-reference-library/**`, `skills/design/visual-reference-library/SKILL.md`, `skills/design/frontend-design/SKILL.md`, `skills/design/layout-flow-proposals/SKILL.md`, `helpers/efeitos/**`, `agents/ui-ux-designer.md`, `agents/frontend-developer.md`, `.claude/skills/design-reference/SKILL.md`, `docs/wiki/external-sources/evaluated-repositories.md`

## Context

The repository kept a Brazilian Portuguese library of website references under `acervo-referencias/`. It held 800 website references for 20 business segments and 60 original animation effects with a demo page. Its folder sat outside every shipped tree, so no bound project received it. Agents that design public sites could not reach it, and the library was only useful to the maintainer.

The library holds two kinds of content:
- **Our own text and effects.** The reference notes, the effect code and the demo page were written in this repository. That the effects are original is the contributor's statement; it has not been verified independently.
- **Links to third-party work.** Each note links to Behance, Dribbble, Pinterest and motion-site pages. Those works belong to their authors.

Forces:
- Agents need the library at the moment they design a public site with an open visual direction, or when a page needs a motion idea.
- The library is about 1.1 MB, and most of it is text. Shipping it to every project adds that weight to every bind.
- The notes are in Portuguese, while the rest of the repository is in English.
- Third-party links go stale, and the 182 Dribbble links have not been reopened since they were collected.
- Reusing a reference too literally risks sameness: several client sites end up looking like the same competitor.

## Decision

1. The reference library moves to `skills/design/visual-reference-library/`, one folder per segment, with the notes kept in pt-BR. The 60 effects and their prompts in `efeitos/` ship with the skill. A new English `SKILL.md` in that folder routes agents to the right segment and tells them how to use a reference or an effect.
2. The library ships to every bound project through the normal skill path (ADR-0111). It reaches the claude, opencode and codex providers the same way as other shipped skills.
3. Only the test and build tools, the effect catalogue (`catalogo.json`) and the demo page move to `helpers/efeitos/`. The `helpers/` tree is stripped from the package, so these files never reach a bound project.
4. `ui-ux-designer` and `frontend-developer` load the skill for public sites that have an open visual direction, or when a page needs a motion idea. For an open direction the agent must read at least one segment file before it proposes a direction; an optional read was skipped in QA. The skill ranks below the user's words, the design system and client facts (`skills/design/frontend-design/SKILL.md`). A reference informs a choice and never replaces one.
5. `/design-reference` (contributor-only) first checks `docs/wiki/external-sources/evaluated-repositories.md`. It can then add library entries or effects.
6. No installer, CLI command or bind behavior changes.

## Consequences

### Positive
- Every bound project gets the library through the skill path, with no new install step.
- Agents can pick a segment reference or a motion idea when a public site has no direction yet.
- The effect catalogue and demo page stay out of client projects.

### Negative
- The shipped skill adds about 1.1 MB to every bind. Most of it is pt-BR text that agents read only on demand.
- The notes are in Portuguese, so the skill's English routing and the library's content differ in language. This is an accepted exception to the English-only rule (CLAUDE.md § Language).
- Linked third-party pages go stale over time. The 182 Dribbble links have not been reopened, so their status is unknown.
- Sameness risk: when a reference is used too literally, a site can look like the competitor it was copied from. The skill tells agents to take the idea, not the layout, and to run the competitor test of `skills/design/frontend-design/SKILL.md` § Finding the Identity before they ship.
- Thumbnails are never shipped from git. Any preview image has to be fetched or generated locally.

### Neutral
- Rights: the repository license covers our own text and effects. It does not cover the linked third-party work, which stays with its authors. The skill says so, and the README states it.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep the library in a root folder and add new allowlist entries so it ships | Adds a new shipped tree outside `skills/`, so the allowlist and the path-budget checks have to learn a second layout. A skill folder already has the path, listing and provider handling it needs. |
| Ship a Python search script next to the library | Agents need the reference content and the rules for using it, not a search tool. A script would also be a second provider-facing surface to test on all three providers. |
| Keep the library contributor-only | The maintainer's own agents would keep the library, but bound client projects that design public sites would never see it, which was the reason for moving it. |

## Verification

- `tests/test_visual_reference_library.py` checks the library's layout and the routing in its `SKILL.md`.
- `tests/test_shipped_path_budget.py` keeps every shipped path under the 120-character budget.
- `bash scripts/index-lint.sh` checks the ADR index rows.
- `bash helpers/size-limits.sh` counts lines in agent, command and skill files. It does not read the library's content.
- `python3 helpers/canonical-facts.py` fails on claims recorded as wrong in `canonical-facts.json`.
- `bash .github/scripts/ci/02-readme-sync.sh` checks the README and README.pt-BR pairs.
