# ADR-0122: Static-site projects use a site docs layout and the workflow commits every document it writes

**Date:** 2026-12-23  
**Status:** Accepted  
**Deciders:** project maintainer, software-architect  
**Amends:** [ADR-0045](0045-a-gated-pre-implementation-documentation-flow-is-the-default-docs-layout-for-new-projects.md) (a third layout), [ADR-0067](0067-client-briefing-and-brand-guide-are-client-level-docs-with-private-inputs-kept-out-of-git.md) (decision 10, the kit's folder), [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md) (which documents the engine commits), [ADR-0086](0086-workflows-pause-for-an-approval-step-and-take-intake-options-static-site-layouts-are-high-fidelity-portable-prototypes.md) (§ 3, where the site's files live), [ADR-0092](0092-standalone-tools-are-workflow-definitions-of-kind-tool-run-on-a-bound-project.md) (decision 7, the kit's folder), [ADR-0093](0093-a-workflow-s-project-step-writes-the-framework-instruction-blocks-from-shipped.md) (the `configure` sub-step, which now also writes `docs_layout`), [ADR-0096](0096-layout-changes-are-previewed-before-implementation-through-a-runtime-capability.md) (`layout-previews` also exists in `site`)  
**Relates to:** [ADR-0093](0093-a-workflow-s-project-step-writes-the-framework-instruction-blocks-from-shipped.md) (the `configure` sub-step)  
**Applies to:** `scripts/lib/doc-layouts.json`, `scripts/lib/devteam/project.py`, `scripts/lib/devteam/project_step.py`, `scripts/lib/devteam/workflow.py`, `scripts/lib/devteam/workflows/*.json`, `scripts/docs-migrate.py`, `commands/setup.md`, `skills/shared/docs-templates/**`

## Context

The static-site workflow recorded no `docs_layout`, so its projects used `development`. That had three costs:

- `design/` mixed brand assets, the design system, the layout proposals with their JSON state, and the prototype.
- `/devteam:setup` run afterwards sees a `new` project without `docs/project.md` and records `gated`. The
  documents already written then no longer resolve.
- The briefing, SEO guide, content map, design system and implementation plan stayed uncommitted.
  `/devteam:sprint` starts worktrees from committed history, so it had to stop before the first sprint.

Projects already bound must keep their files where they are (No-Destruction Rule).

## Decision

1. **A third docs layout, `site`.** Its column in `doc-layouts.json` equals `development` except for three keys.
   Files placed beside a document follow it, so `og-image/`, `layouts/` and the directions and approval JSON
   need no key.

   | Key | `development` and `gated` | `site` |
   |---|---|---|
   | `brand-guide` | `design/brand-guide.md` | `brand/brand-guide.md` |
   | `layout-proposals` | `design/layout-proposals.md` | `design/proposals/layout-proposals.md` |
   | `logo-kit` (new key) | `design/kit-logomarca/` | `brand/logo-kit/` |

   `site` has none of the gated flow's stages or readiness checks. Amended 2026-12-23: `prd`, `trd`,
   `design-flows` and `design-map` gained the same paths in `development` and `site` (ADR-0045), so the
   three-key difference still holds.
2. **The project step records it, for new projects only.** A definition declares `setup.docs_layout`. The
   `configure` sub-step writes it before any client file is copied, and only when `project.json` has no
   `docs_layout`, the repository has no commits, and no document or folder sits at a path `site` would move
   (the three keys above, what is written beside them and their archived versions). A project with such files
   keeps its layout, and the step message says why. One function in `project.py` writes the key, for this
   step and for `docs-migrate.py set-layout`.
3. **Setup never replaces a recorded layout**, on `FIRST_RUN` as well as `REFRESH`. The health check reports
   `site` as OK and offers it no migration.
4. **The kit's folder is a map key.** Commands, skills and workflow definitions resolve `logo-kit` and never
   type the folder name. `{doc:logo-kit}` is the folder. The new placeholder `{inside:KEY:PATH}`, and the
   artifact form `{inside, path, key}`, name a file in a mapped folder under the path rules of `beside`. File
   names in the kit do not change, `/icones/` included: they are its documented identifiers and the site's
   public URLs.
5. **The engine commits the five remaining outputs**, through the same filters and secret scan as the other
   steps, in private and public repositories. The design system's `tokens.css` passes the `prototype` check.
   The commands themselves still never commit.
6. **Archives stay `-v<N>` beside the current set.** An archive takes the current folder's name.

## Consequences

### Positive
- Brand material, proposals and the prototype are separate, and the kit's folder has an English name.
- The plan is in git when the workflow ends, so sprints start from it.
- A later change to the kit's location is an edit to the map.

### Negative
- **In a public repository the briefing is published with no review stop.** It keeps business contact details,
  and an agent redacts the personal data, so it can miss something; removing it later means rewriting git
  history. The maintainer chose this over a private-only condition. The client's original files stay
  git-ignored, and byte-for-byte copies of them are refused.
- **Accepted risk: injected instructions in a client file.** A malicious client file could instruct the agent to
  copy local data into the briefing, which is committed and pushed with no review, public repositories
  included. The user accepted this risk.
- **Known limit: the implementation plan's commit is per file.** A user's uncommitted draft inside a file the
  step also edits, or saved while the step runs, is committed with it.
- Three layouts to keep working, and the kit has two folder names across projects.
- An older CLI rejects `site` as an unknown layout: every machine that uses the project must be updated.

### Neutral
- Existing projects are unchanged. No migration to `site` exists: `docs-migrate.py` moves mapped documents, not
  the files beside them.
- A standalone tool follows its project's layout. Its run folder holds a `project.json` (ADR-0092 § 3), and the layout is read from that file, not assumed to be `development`.
- The `--json` shape and the artifact keys do not change.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Use `gated` for these projects | Its Definition of Ready would mark the site's frontend tasks `[NOT-READY]`: the workflow writes no flows or approved screens |
| Change the `development` paths | Existing projects would stop finding their files, or need a move nobody approved |
| Rename the kit's folder in every layout | The same problem for every existing kit |
| Keep `kit-logomarca/` in `site` too | Needs no key or placeholder, but the maintainer wanted an English folder name in the new standard |
| Rename the kit's files to English | Changes a client deliverable, the `/icones/` commit check and public URLs |
| Commit the briefing only in private repositories | The maintainer chose one behavior for every repository |
| Move archives to one folder | Breaks relative links and the ignore rule that covers archived client photos |
