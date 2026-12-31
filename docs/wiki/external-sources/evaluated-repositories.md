# Evaluated external repositories and skills

**Origin:** catalog of external repositories, skills and plugins this project has analyzed, built from the repository history and a session on 2026-12-29/30 | 2026-12-30
**Tags:** github.com, github, analisado, analise, mattpocock, ponytail, alethe, hallmark, adhd, user-qa

> Before you analyze an external repository, skill or plugin, search this file for its URL and name. If it is listed, tell the user it was already analyzed, when, at which commit and with what result, then offer to check only what changed since that commit.

---

## What it is
One row per repository or skill, with the date analyzed, the commit, the license, the focus, the outcome and where the result lives. Vendored copies and their pins are in `skills/third-party/sources.json`; this file points to that file and does not repeat the hashes.

## How to use it
1. Search this file for the URL and the repository name.
2. If listed, answer with the row: date, commit, outcome, and where the result lives. Then offer to diff from that commit, for example `git log <commit>..HEAD` for our code or the upstream compare view for the source, instead of repeating the work.
3. A different skill, or a different focus in a listed repository, is a new analysis. Add a row for it, or a new row for the same repository.
4. If not listed, analyze it, then add a row. Write `not recorded` for any unknown date, commit, license or reason.

## Outcome words
- **vendored**: copied unchanged into `skills/third-party/`, pinned by commit and content hash (ADR-0047).
- **adapted**: ideas or wording rewritten into our own skills, ADRs or plugins. Nothing copied.
- **partly adapted**: some of the source was adopted and the rest rejected. The row says which part.
- **proposed**: not on `main` yet, either in a plan or on an unmerged branch. Not shipped.
- **already covered**: the project already does this.
- **rejected**: evaluated and not adopted. The row gives the reason when one is recorded.
- **in evaluation**: analysis has started and has no result yet.

## Evaluated in this session (2026-12-29/30)
Nothing in this table is implemented. Ideas marked `proposed` belong to `docs/development/plan-external-sources-improvements.md`, a plan approved on 2026-12-30.

| Source | Analyzed | Commit | License | Focus | Outcome | Where |
|---|---|---|---|---|---|---|
| https://github.com/mattpocock/skills (39 skills) | 2026-12-29/30 | 558baad362af1352fb24c7998d758ba15ed8d581 (2026-12-28) | MIT | software planning | proposed: question rounds (`grilling`), sprints with an observable result (`to-tickets`), checking the user's claim against the code and a stricter ADR threshold (`domain-modeling`). Rejected: `wayfinder`, a separate `grilling` skill, a prototype skill. No skill vendored | `docs/development/plan-external-sources-improvements.md` (approved 2026-12-30) |
| https://github.com/tech-leads-club/agent-skills, `packages/skills-catalog/skills/(development)/tlc-spec-driven` v5.1.0 only | 2026-12-29/30 | 5f4930b79f6b9f2e7df76d4dc21376a88e95b5e0 (2026-12-25) | skill CC-BY-4.0, repository MIT | specs, tasks, splitting planned work | proposed: spec check before approval, proof tied to each requirement, coverage check in every layout. Rejected: its scripts, state files, format changes | `docs/development/plan-external-sources-improvements.md` (approved 2026-12-30) |
| https://github.com/obra/superpowers | 2026-12-29/30 | 522986dabe61efd8bee711a6ffe30df679cf6195 (2026-12-11) | MIT | discussing the idea, tasks, tests, code review | proposed: discovery sized to the request, task size, red test for the right reason, checking a finding before applying it. Rejected: deleting code written before its test, full suite every time | `docs/development/plan-external-sources-improvements.md` (approved 2026-12-30) |
| https://github.com/dietrichgebert/ponytail v5 | 2026-12-29/30 | c01848810e995f356b91dfcf5d1d24fa8c5dda67 (2026-12-14) | MIT | simplest solution before writing code | adapted (ADR-0114, shipped switched off, commit 8eb436b, 2026-12-15). Proposed: fixes to that text. Rejected: installing the plugin | ADR-0114 |
| https://github.com/backnotprop/pstack (mirror of `cursor/plugins/pstack`, by Lauren Tan) | 2026-12-29/30 | dc8edf6e5e0dcff3bfd5ab6e4390916df0ad0c44 (2026-12-29) | MIT | checking that code does what it should | proposed: proof of behavior before "done". Rejected: multi-model review, formal verification | `docs/development/plan-external-sources-improvements.md` (approved 2026-12-30) |
| https://github.com/Codeminer42/skills, `user-qa` (also `review-that-runs/references/browser.md`) | 2026-12-30 | b12541d904371cadd65c863a20ceb36a30802b90 (2026-12-22) | MIT | browser QA as a user, with video and screenshots | proposed: QA uses the screen, a screenshot per screen scenario, video only when an image is not enough, console and failed requests as findings. Rejected: its runner, schema, publishing to claude.ai. The repository's other skills were not evaluated | `docs/development/plan-external-sources-improvements.md` (approved 2026-12-30) |
| https://github.com/Kc1t/alethe-orchestrate-skill | 2026-12-30 | bcc53a604edafdcbf41973e6690af889f85c919a (2026-12-13) | MIT at repository level, none stated in the skill | orchestration, saving context, quota and costs | proposed: a usage limit is a pause and not a stall, check remaining usage before a long run, one agent per independent piece of work. Already covered: cost reports. Rejected: its runner, workers from other providers, dollar budgets | `docs/development/plan-external-sources-improvements.md` (approved 2026-12-30) |
| https://github.com/nutlope/hallmark v2.0.0 | 2026-12-30 | 04977e15f3dfd6ee4b74c887dac3eb52665d6c92 (2026-11-11) | MIT; its remote photo index has per-photo licenses | UI pages with their own identity, avoiding generic AI looks | proposed: identity taken from client facts, a competitor swap test, exemptions, one reviewer check with evidence. Rejected: vendoring it, its linter, its seeded theme draw | `docs/development/plan-external-sources-improvements.md` (approved 2026-12-30) |
| https://github.com/ayghri/i-have-adhd | 2026-12-30 | 658a9d0ff51e087300d864d8fa3569426337f997 (2026-12-10) | MIT | direct replies, details later | second analysis. Proposed: details later but never hidden, what the user must do near the top, shorter step updates. Rejected: always-on hook, a new skill, time estimates | `docs/development/plan-external-sources-improvements.md` (approved 2026-12-30); first analysis in the retroactive table |

**Confirmed: discovery-mode reuses superpowers text without credit.** superpowers `skills/brainstorming/SKILL.md` at commit e7a2d164 contains the sentence ending "This applies to EVERY project regardless of perceived simplicity." inside a `<HARD-GATE>` block, under the heading "This Is Too Simple To Need A Design". Our `skills/shared/discovery-mode/SKILL.md` at commit 6bb74be (2026-05-04) has the same sentence and block, under the heading "This Is Too Simple To Need Discovery". The orchestrator compared both files. The MIT notice that must travel with the copied text is missing. A fix (credit and notice, or a rewrite in our own words) is proposed in the plan and is not applied.

## Evaluated before this session (retroactive)
Dates are the first vendoring or decision commit in the repository, because no analysis date was recorded. Commits are the pins in `skills/third-party/sources.json` when they exist.

| Source | Analyzed | Commit | License | Focus | Outcome | Where |
|---|---|---|---|---|---|---|
| https://github.com/emilkowalski/skills (`emil-design-eng`, `review-animations`, `break-ui`, `mobile-native`, `animation-performance`) | 2026-10-25 (vendored dea040c; four more in 757e299, 2026-11-27) | 64eb3deb9a5fbfa041faf783e0bc3fd635872e9c | MIT | UI polish, animation review, native mobile feel | vendored | `skills/third-party/sources.json`, ADR-0047 |
| https://github.com/pbakaus/impeccable | 2026-10-25 (dea040c) | 3671d50f0ac9a662ce0615e85a256110c9cd720b | Apache-2.0 | frontend design critique and polish | vendored, instructions only (launcher and binary left out) | `skills/third-party/impeccable/`, ADR-0047 |
| https://github.com/nextlevelbuilder/ui-ux-pro-max-skill | 2026-10-25 (dea040c) | d14efff8ed1faa4187f004f79926f428c8074ec7 | MIT | UI/UX design data and rules | vendored | `skills/third-party/ui-ux-pro-max/`, ADR-0047 |
| https://github.com/hardikpandya/stop-slop | 2026-10-29 (7dc4853) | 8da1f030185bdfe8471220585162991eaeb970e9 | MIT | removing AI writing patterns from prose | vendored | `skills/third-party/stop-slop/` |
| https://github.com/cloudflare/security-audit-skill | 2026-11-09 (d506595) | c1c8a8c1471069fb0e188eeaff69b8e8db6564a8 | MIT | security audit of code and APIs | vendored; first vendored security skill | `skills/third-party/security-audit/`, ADR-0047 |
| https://github.com/GoogleChrome/modern-web-guidance | 2026-11-15 (535e04a) | 4dd968349e54ca45a05dd5c818fb035c9054b022 | Apache-2.0 | web platform guidance (Baseline status) | vendored, Markdown only; its CLI is never run (hook 03c refuses it) | `skills/third-party/modern-web-guidance/`, ADR-0047 |
| https://github.com/ehmo/platform-design-skills | not recorded | not recorded | not recorded | Apple HIG and Material 3 rules | adapted, inside impeccable's iOS and Android references, rewritten | `skills/third-party/impeccable/NOTICE.md` |
| https://github.com/trailhq/Trail-Code | 2026-10-25 (ADR-0048) | not recorded | not recorded | delivering knowledge by code at the moment it matters | adapted: the per-prompt recall design | ADR-0048 (amended by ADR-0109) |
| https://github.com/colbymchenry/codegraph | 2026-11-29 (ADR-0075) | not recorded | MIT | code graph served over MCP | adapted as a plugin, not vendored | `plugins/codegraph/`, ADR-0075, ADR-0083, ADR-0106 |
| Graphify (code-structure layer; URL not recorded) | not recorded | not recorded | not recorded | code structure index | rejected: replaced by CodeGraph | ADR-0075 |
| https://github.com/mksglu/context-mode | 2026-12-12 (plugin added, 8d49836) | not recorded | not recorded | token-saving context integration | adapted as a plugin | `plugins/context-mode/` |
| https://github.com/rtk-ai/rtk | 2026-12-12 (plugin added, 8d49836) | not recorded | not recorded | token-saving CLI proxy | adapted as a plugin | `plugins/rtk/`, `CLAUDE-md/` (RTK note) |
| https://github.com/zilliztech/memsearch | 2026-12-15 (ADR-0109) | not recorded | not recorded | hybrid semantic memory search | rejected for core; deferred as an optional plugin candidate | ADR-0109 |
| https://github.com/ayghri/i-have-adhd | 2026-12-15 (read for memory; `docs/development/plan-memory-retrieval-hardening.md` section 1) | not recorded | not recorded | output-style skill: re-injection after compaction, next action first, capped lists | partly adapted: re-delivery after compaction, a capped list with the rest reachable, next action first, scenario evals (plan items 6, 8, 9, 11). Rejected: the output skill itself (item 20). No commit recorded | ADR-0109; `docs/development/plan-memory-retrieval-hardening.md`; second analysis in the session table |
| https://github.com/artemnovitckii/content-skills (`dumbify`) | 2026-12-15 (ADR-0115) | not recorded | MIT | plain-language replies, shorter sub-agent reports | adapted: the plain-language rule and output budget, written for engineers. Not adopted: its social-media reader target and grade level. No text copied | ADR-0115; `skills/shared/plain-language/SKILL.md` |
| https://github.com/greensock/gsap-skills (GSAP facts) | 2026-12-29 | aed9cfd3277740755f6bfc1155c7aa645403b760 | MIT (per reference) | GSAP motion in the interface | adapted: reference facts rewritten, GSAP as the default rejected | `skills/architecture/frontend-patterns/references/gsap.md` |
| https://github.com/emilkowalski/skills (`choreograph`, `improve-animations`) | 2026-12-29 | 3ee2f065beba5b627beba0217d79d17b9c2a8423 | MIT | motion in a live interface | vendored: `choreograph`, `improve-animations` (pinned in `skills/third-party/sources.json`) | `skills/third-party/choreograph/`, `skills/third-party/improve-animations/`, `docs/development/plan-motion-references.md` |
| Remotion skills repository (URL not recorded) | 2026-12-29 | not recorded | no license file | video motion skills | rejected: no text copied; the framework is free for up to 3 employees, larger teams need a company license | `docs/development/plan-motion-references.md` |
| Seven animation skills in a video (names not recorded) | 2026-12-29 | not recorded | not recorded | video and GIF rendering | rejected: none vendored; useful facts rewritten | `docs/development/plan-motion-references.md` |
| https://github.com/vercel-labs/agent-skills (`web-design-guidelines`) | not recorded | not recorded | not recorded | web interface review | not recorded: ships with the framework, no evaluation found | `skills/design/web-design-guidelines/SKILL.md` |

## Gotchas
- Name-only lookups: a prompt that names a catalogued repository by its short name hits the index row only when the name is one of the 10 keywords (`ponytail`, `mattpocock`, `alethe`, `hallmark`, `adhd`, `user-qa`) and the prompt has a second keyword too (for example `analise`, `analisado`, or a GitHub word). A name alone, or a name outside the 10 keywords (`superpowers`, `pstack`, `tlc-spec-driven`, the Remotion repository and the other rows), misses. A search by name still finds this file, because the "Read it when" cell names the main sources.
- A row with `not recorded` is still a record. Do not invent a date or commit to fill it.
- Adding a source: add one row to the right table with the same columns and an outcome word from the list. Then choose keywords: the owner/repo name, the short name, and one analysis word, all distinctive. Keep the index Keywords equal to the entry Tags (max 10 terms, and a generic word such as `github` counts against that budget). When the budget is full, replace the least distinctive term or split the catalog into one entry per domain, and say so in the report.

## References
- `skills/third-party/sources.json`, `skills/third-party/README.md`: vendored skills and their pins
- ADR-0047, ADR-0048, ADR-0075, ADR-0083, ADR-0106, ADR-0109, ADR-0114
- `docs/development/plan-motion-references.md` (the motion work, merged into the `feat/visual-reference-library` branch of ADR-0138's PR)
