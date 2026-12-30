---
name: frontend-done-checklist
description: Pre-delivery checklist for frontend tasks — run it before declaring any task complete.
---

# Frontend Done Checklist

Run through every item before declaring a task complete:

- [ ] Matches the design system (colors, spacing, typography, component patterns) — cross-checked against `docs/development/reuse-guidelines.md` when it exists, not just self-assessed
- [ ] New or restyled surface: passed `frontend-design` § Before Done
- [ ] If `ui-ux-designer` produced a Design Review this session, every `[ISSUE]` in it is resolved (not just `[SUGGESTION]`)
- [ ] Responsive — tested at 375px (mobile), 768px (tablet), 1280px+ (desktop)
- [ ] Accessible — keyboard navigable, no missing ARIA labels, sufficient contrast
- [ ] No console errors or warnings
- [ ] No hardcoded strings for international projects (use i18n keys)
- [ ] LCP checked in the lab (Lighthouse or DevTools) against the thresholds in `.dev-team-agents/skills/architecture/performance-budgets/SKILL.md`; field data decides
- [ ] No duplicate/redundant API calls — checked against `.dev-team-agents/skills/architecture/data-fetching-integrity/SKILL.md` (network panel: no repeated identical requests per action, no re-fetch on every render, no avoidable waterfall)
- [ ] Lint and type check pass, or are handed over in the `Checks` table (`scoped-test-execution` § Checks Handoff)
- [ ] Every scenario, criterion or bug has its `Proof:` line, or is reported `not verified` (`.dev-team-agents/skills/shared/scoped-test-execution/SKILL.md` § Proof of Behavior); with no browser to open, a screen goes under **Screens to check**
- [ ] No debug artifacts
- [ ] Browser console: no errors; warnings that require disproportionate effort may be skipped but must be noted
- [ ] No `dangerouslySetInnerHTML` / `v-html` with unsanitized content
- [ ] No auth tokens or PII stored in `localStorage` / `sessionStorage`
- [ ] Tests covering the change pass — load `.dev-team-agents/skills/shared/scoped-test-execution/SKILL.md` **before** invoking any test runner and derive the scope from it; the full suite runs only if the user explicitly asked in this session
- [ ] Public indexable surface: main content and price/availability are in the initial server HTML (JSON-LD preferred there), and the SEO gate (`seo-specialist`) has run — rules in `.dev-team-agents/skills/design/seo-optimization/SKILL.md`
- [ ] Bundle impact reviewed — no new dependency added without checking its size and necessity
- [ ] Visual check offered, never stated — close with the **Visual Check Gate** (`.dev-team-agents/skills/shared/interaction-patterns/SKILL.md`), not a plain-text "check it in the browser" line; as a sub-agent, end your report with a **Screens to check** list so the orchestrator asks it
- [ ] Commit message follows project convention — if none is defined, load and follow `.dev-team-agents/skills/shared/conventional-commits/SKILL.md`
- [ ] No Claude attribution in commit messages or PR body — never add "Co-Authored-By: Claude", "🤖 Generated with Claude Code", or any AI/Claude reference; authorship belongs only to the authenticated git user
