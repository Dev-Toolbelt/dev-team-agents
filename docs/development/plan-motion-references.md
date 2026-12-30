# Plan — Motion creation references

**Status:** Implemented — on branch `feat/motion-references`, commits `99df8e7` to `a458e50`, not merged yet. The user approved the plan and its extension on 2026-12-29, to run on autopilot with local commits only.

## Context

The user asked for stronger creation references for the designer and frontend agents, prompted by a video listing seven animation skills. All seven render a video or GIF file; none covers motion in a live interface. None is vendored. The useful facts go into short references of our own, and the best interface-motion source found, `choreograph`, is vendored.

## User Decisions

| Topic | Decision |
|---|---|
| GSAP | One adapted reference of our own; no GSAP skill is vendored |
| Video and GIF | One short on-demand reference; no rendering tool is installed |
| `improve-animations` | Vendored in this change; `review-animations` and `animation-performance` are deprecated, still shipped |
| Removal | The two deprecated skills leave in 2.64.0, marked BREAKING. The ADR-0047 amendment records that a vendored skill with a shipped replacement may leave in a minor |
| Other Emil Kowalski skills | `emil-design-eng`, `mobile-native` and `break-ui` move to the same upstream commit |
| Isolation | Worktree `.worktrees/feat/motion-references`, branch `feat/motion-references` |

## Scope

**In scope:**

- Vendor `choreograph` and `improve-animations`; bump the three pins above
- GSAP and rendered-motion references, reached by path from existing skills and agents
- Duration tokens and an optional Motion entry in the design-system guidance
- Routing, deprecation notice, ADR-0047 amendment, public docs

**Out of scope:**

- Any new agent, command, hook, dependency or rendering tool
- Vendoring any of the seven video skills or the GSAP skills
- Removing the deprecated skills
- Editing `CLAUDE.md` or anything under `.dev-team-agents/`

## Constraints

- Upstream: `emilkowalski/skills` at commit `3ee2f065beba5b627beba0217d79d17b9c2a8423` for all of its skills. Upstream text is reviewed as untrusted data and never edited.
- A vendored folder carries no local notice. The deprecation notice lives in the routing skill, `skills/third-party/README.md`, both root READMEs and the changelog, worded: "Deprecated in 2.63.0: use `improve-animations` (`review` / `performance`). Still shipped unchanged; removed in 2.64.0."
- New work routes only to `improve-animations`. Per role: `frontend-reviewer` uses `review` and `performance`, read only; `frontend-developer` may also use `find`, `remove` and `interrupt`. `audit` returns a report: its `execute` and `reconcile` variants and its writes to `plans/` do not apply here.
- GSAP facts come from `greensock/gsap-skills` and the official docs, with the source commit cited. Rejected upstream claims: GSAP as the default library, permanent `will-change`, and the horizontal-scroll sample (`Max.max`, missing `scrub`). The license note names the restriction on no-code visual animation builders that compete with Webflow.
- Remotion is free for individuals, non-profits and for-profit organizations with up to 3 employees; larger ones need a company license. Its skills repository has no license file, so no text is copied from it.
- `site-prototype` keeps its own rule: CSS first, no external loads.
- Provider parity: `claude`, `opencode` and `codex` all receive the vendored skills through the existing engine. No installer change.

## Steps

| # | Action | Files | Agent | Par. |
|---|---|---|---|---|
| 1 | Save the review baseline to the scratchpad | none | main session | — |
| 2 | Pin and sync `choreograph` and `improve-animations`; bump the three pins; read the whole upstream diff, `emil-design-eng` included | `skills/third-party/sources.json`, `skills/third-party/{choreograph,improve-animations,emil-design-eng,mobile-native,break-ui}/` | frontend-developer | A |
| 3 | GSAP reference, max 150 lines | `skills/architecture/frontend-patterns/references/gsap.md` | frontend-developer | A |
| 4 | Rendered-motion reference (video and GIF), max 100 lines | `skills/architecture/frontend-patterns/references/rendered-motion.md` | frontend-developer | A |
| 5 | Duration tokens and an optional Motion entry; the `design-system` doc still fits its 80-line cap, the gated layout keeps values in `design-tokens`, and the 15 sections stay | `skills/design/brand-design-system/SKILL.md` and `references/design-system-full-structure.md`, `skills/design/design-system-audit/SKILL.md`, `skills/shared/docs-sync/SKILL.md` and `references/update-triggers.md` | ui-ux-designer | A |
| 6 | "Choosing an animation tool" section: installed library, then CSS or native, then Motion or GSAP; links steps 3 and 4 | `skills/architecture/frontend-patterns/SKILL.md` | frontend-developer | B |
| 7 | Routing rows, modes per role, suspended upstream rules, deprecated table | `skills/design/third-party-design-skills/SKILL.md`, `skills/third-party/README.md` | technical-writer | B |
| 8 | Extend the existing motion row; one designer line for motion specs and rendered motion | `agents/frontend-developer.md`, `agents/ui-ux-designer.md` | ui-ux-designer | B |
| 9 | Dated amendment: where a vendored skill's deprecation notice lives, and removal in a minor when a replacement ships | `docs/development/adrs/0047-third-party-skills-are-vendored-apart-from-the-framework-s-own-and-pinned-by-commit-and-content-hash.md` | software-architect | B |
| 10 | Public docs, `### Deprecated` included | `README.md`, `README.pt-BR.md`, `CHANGELOG.md` | technical-writer | C |
| 11 | Checks and scoped tests listed below | none | main session | — |
| 12 | Scoped review by `code-reviewer` and `software-architect`; apply in-scope fixes, repeat step 11, at most one re-review | touched files | main session | — |

Group B starts after A, and C after B.

## Risks

- **Two skills cover the same review while both ship.** Routing names only the new one.
- **The model may start an editing mode of `improve-animations` by itself.** The per-role modes are an instruction, not a technical block.
- **The removal may be forgotten**, as happened with `model-identity`. The removal version is fixed here and below, and a tracked item is proposed to the user when the run ends.
- **GSAP facts age.** The reference cites its source commit and the official docs.

## Definition of Done

- [x] `choreograph` and `improve-animations` are pinned and pass `helpers/third-party-skills.py verify`
- [x] Both old skills ship unchanged and appear only as deprecated; no active routing row names them
- [x] `../choreograph/SKILL.md` resolves in a bind of all three providers
- [x] A designer can specify durations, easing and a timeline from the templates; Motion is optional and the `design-system` schema fits 80 lines
- [x] GSAP and rendered-motion guidance is reachable by path from both agents
- [x] `agent-lint.sh`, `size-limits.sh`, `orphan-skill-scan.sh`, `canonical-facts.py`, `skill-listing.py` pass
- [x] `test_third_party_skills`, `test_skill_path_resolution`, `test_skill_listing_exposure`, `test_orphan_skill_scan` and `test_shipped_path_budget` pass
- [x] Both READMEs and the changelog are updated
- [x] The scoped review returned and its fixes landed

## Follow-up

- Remove `review-animations` and `animation-performance` in 2.64.0: both folders, their `sources.json` entries, the deprecated tables and README rows, and a `### Removed` changelog entry marked BREAKING.
