# Plan — Site docs layout and committed workflow outputs

**Status:** Approved — the user approved the revised plan on 2026-12-23, to run on autopilot with local commits only.

## Context

The user asked for improvements and standardization in the static-site workflow, mainly in where its documents are stored. Reading the code showed:

- The workflow records no `docs_layout`, so its projects use `development`. There, `design/` mixes brand assets, the design system, layout proposals with their JSON state, and the prototype.
- `briefing`, `seo-guide`, `content-map`, `design-system` and `site-plan` have no `commit` block. `/devteam:sprint` starts worktrees from committed history, so it stops and asks before the first sprint.
- `/devteam:setup` run after the workflow would detect `FIRST_RUN` for a `new` project and record `gated`. The documents already written would then no longer resolve.

## User Decisions

| Topic | Decision |
|---|---|
| Folder standard | A new `site` docs layout for new static-site projects |
| Commits | The engine commits all five remaining outputs in every repository, public ones and the briefing included. There is no visibility condition |
| Logo kit naming | Only the folder is renamed, to `logo-kit/`. The file names inside it stay |
| Archived versions | `-v<N>` beside the current set, as today |

## Scope

**In scope:**

- The `site` layout, recorded by the workflow's project step
- A `logo-kit` map key, and every reader of the kit folder resolving it
- `commit` blocks for the five steps
- `/devteam:setup` and the health check keeping a layout that is already recorded
- ADR, tests and documentation

**Out of scope:**

- Moving files in an existing project, or offering a migration to `site`
- Renaming files inside the kit; `/icones/` stays
- Changing the archive rule, the `gated` flow or the desktop app
- Making the workflow write `design-system`, `docs/project.md` or the wiki index

## Target Layout

```text
docs/
  product/
    client-inputs/            git-ignored
    briefing.md  seo-guide.md  content-map.md
  brand/
    brand-guide.md            only when /devteam:brand runs
    logo-kit/
    og-image/
  design/
    design-system-full.md  tokens.css
    proposals/
      layout-proposals.md  layout-directions.json  layout-approval.json
      layouts/
    site-prototype.md
    prototype/
  specs/
  backlog/
  development/reuse-guidelines.md
```

The `site` column of `scripts/lib/doc-layouts.json` equals the `development` column except for these keys:

| Key | `development` | `gated` | `site` |
|---|---|---|---|
| `brand-guide` | `design/brand-guide.md` | `design/brand-guide.md` | `brand/brand-guide.md` |
| `layout-proposals` | `design/layout-proposals.md` | `design/layout-proposals.md` | `design/proposals/layout-proposals.md` |
| `logo-kit` (new) | `design/kit-logomarca/` | `design/kit-logomarca/` | `brand/logo-kit/` |

`og-image/` follows `brand-guide`. `layouts/` and the two JSON files follow `layout-proposals`. They need no key of their own.

## Logo Kit Folder

`logo-kit/` applies to the `site` layout only. Existing projects keep `design/kit-logomarca/`: nothing moves, and reruns, resumed runs, zips and archives keep the old name. In `site`, the zip is `logo-kit.zip` and an archive is `logo-kit-v<N>/`.

Every place that names the folder:

| Area | Files |
|---|---|
| Commands | `commands/logo-kit.md`, `commands/layout.md`, `commands/prototype.md` |
| Skills | `skills/design/logo-kit/SKILL.md`, `skills/design/og-image/SKILL.md`, `skills/design/brand-design-system/SKILL.md`, `skills/design/site-prototype/SKILL.md`, `skills/design/site-prototype/references/astro-target.md` |
| Site workflow | `scripts/lib/devteam/workflows/static-site.json`: four `logo-kit` artifacts, the commit path, and the logo argument of `design-system` and `og-image` |
| Standalone tool | `scripts/lib/devteam/workflows/logo-kit.json`: four artifacts; it follows the project's layout |
| Tests | `tests/test_workflow.py`, `tests/test_workflow_history.py`, `tests/test_static_site_commands_render.py` |
| Docs | `README.md`, `README.pt-BR.md`, `CLAUDE-md/commands.md`; ADR-0067, ADR-0073 and ADR-0092 get amendment notes |
| No change | The commit checks in `scripts/lib/devteam/project_step.py` enforce `/icones/`, not the folder name; the desktop app source does not name the folder; past `CHANGELOG.md` entries stay as written |

## Approach

Add `site` as a third layout. `gated` was rejected because its readiness checks would mark the site's frontend tasks `[NOT-READY]`. Changing the `development` paths was rejected because existing projects would stop finding their files.

Design points fixed here, so that no step has to choose them:

| Point | Rule |
|---|---|
| Declaring the layout | `setup.docs_layout: "site"` in `static-site.json`, validated against the map's `layouts` |
| Writing it | In the project step's `configure` sub-step, before client files are copied, and only when `docs_layout` is absent **and** the repository has no commits. Otherwise the recorded or default layout stays |
| Writer | One shared function in `scripts/lib/devteam/project.py`, atomic and preserving every other key; `docs-migrate.py set-layout` calls it too |
| Kit folder as a whole | `{doc:logo-kit}` in arguments and commit paths, `{"doc": "logo-kit"}` as an artifact. The artifact key stays `logo-kit` and the trailing slash must not change the exported folder name |
| A file inside a mapped folder | New placeholder `{inside:KEY:PATH}` and artifact form `{"inside", "path", "key"}`, with the same path safety rules as `beside` and valid only for a key whose path is a folder. Existing artifact keys do not change |
| CLI output | The `--json` shape does not change |
| Setup | A `docs_layout` already present in `project.json` is never replaced, on `FIRST_RUN` as well as `REFRESH`. A `site` project gets the development document list, resolved through the map, and never the gated skeleton |
| Health check | Category 14 reports `site` as OK and does not offer the `gated` migration |

Commit blocks, each limited to files of at most 1 MiB:

| Step | Paths | Extensions | Message |
|---|---|---|---|
| `briefing` | `{doc:client-briefing}` | `md` | `docs(product): add the client briefing` |
| `seo-guide` | `{doc:seo-guide}` | `md` | `docs(product): add the SEO guide` |
| `content-map` | `{doc:content-map}` | `md` | `docs(product): add the content map` |
| `design-system` | `{doc:design-system-full}`, `{beside:design-system-full:tokens.css}` | `md`, `css`, with `html: "prototype"` so the CSS is checked | `docs(design): add the design system` |
| `site-plan` | `{doc:specs}`, `{doc:overview}`, `{doc:reuse-guidelines}` | `md` | `docs(backlog): add the implementation plan` |

As with today's commit blocks, the engine also pushes these commits when a user runs the workflow. "Local commits only" limits this plan's own autopilot run, not the feature.

## Steps

| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Save the review baseline (main conversation); write the ADR and the amendment notes (`software-architect`) | `docs/development/adrs/`: new ADR, its index, ADR-0045, 0067, 0073, 0086 and 0092 | Medium | --- |
| 2 | Add the layout, `logo-kit` key, `inside` placeholder, guarded layout write and commit blocks (`backend-developer`) | `scripts/lib/doc-layouts.json`, `scripts/lib/docs-root.sh`, `scripts/docs-migrate.py`, `scripts/lib/devteam/{project,project_step,workflow}.py`, `scripts/lib/devteam/workflows/{static-site,logo-kit}.json` | High | A |
| 3 | Resolve the kit by key; make setup and the health check keep a recorded layout; update two-layout wording (`technical-writer`) | Commands and skills of § Logo Kit Folder; `commands/setup.md`, `agents/setup-assistant.md`; skills `docs-templates`, `doc-flow`, `project-context`, `setup-health-check`, `docs-sync`, `interaction-patterns`; `templates/process-template.md`; hand-off text of the five commands where it says the output is left uncommitted in a workflow run | Medium | A |
| 4 | Update and add tests (`backend-test-specialist`) | Tests of § Logo Kit Folder; `tests/test_doc_layouts.py`, `tests/test_project_step.py`, `tests/test_docs_migrate.py`, `tests/test_process_template_mirror.py` | Medium | B |
| 5 | Update user and contributor docs and release notes (`technical-writer`) | `README.md`, `README.pt-BR.md`, `CLAUDE.md`, `CLAUDE-md/commands.md`, `CHANGELOG.md` | Low | B |
| 6 | Scoped review (`code-reviewer`, `security-specialist`, `software-architect`); fix, then lints and scoped tests | Files changed by steps 1–5 | Medium | --- |

Group A starts after step 1, group B after group A, and step 6 last. Steps in a group write different files. Every spawn carries `WORKTREE_PATH` and `BRANCH`.

**Providers:** Claude, opencode and Codex are all in scope. Tests iterate `ALL_PROVIDERS`.

## Risks & Dependencies

- **Risk:** in a public repository the briefing becomes public with no review stop. It keeps business contact details, and an agent redacts the personal data, so it can miss something. Removing it later means rewriting git history. — **Mitigation:** the client's original files stay git-ignored, byte-for-byte copies of them are refused, the secret scan runs, and the ADR and release notes state the exposure. The user accepted this.
- **Risk:** an older CLI rejects `site` as an unknown layout. — **Mitigation:** the release notes say to update every machine that uses the project.
- **Risk:** links from the proposal pages to the kit break, because the pages sit one level deeper. — **Mitigation:** a test covers the relative links in the `site` layout.
- **Risk:** code or text assumes only two layouts. — **Mitigation:** map tests iterate every declared layout, and step 3 updates the wording.
- **Risk:** the `logo-kit` key adds the kit to `doc-path.sh --writable`, which the embedded learn pass may stage. — **Mitigation:** step 6 checks that the pass still stages only what it changed.
- **Depends on:** this file committed on `main` before the worktree is created.
- **Assumption:** the unrelated uncommitted changes in the main checkout stay untouched.

## Definition of Done

- [ ] A new static-site project records `site` before client files are copied, and its files match § Target Layout
- [ ] A project with commits or a recorded layout keeps its layout, and every existing path resolves as before, `design/kit-logomarca/` included
- [ ] The standalone Logo Kit tool works in all three layouts
- [ ] The five outputs are committed in private and public repositories, and client originals never are
- [ ] `/devteam:setup` does not replace a recorded layout, and the health check reports `site` as OK
- [ ] `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`, `helpers/canonical-facts.py` and the scoped tests pass, for every provider
- [ ] ADRs, both READMEs, `CLAUDE.md`, `CLAUDE-md/commands.md` and the release notes are updated
- [ ] The scoped review has returned, its in-scope fixes are applied, and this file's status line is updated with evidence
