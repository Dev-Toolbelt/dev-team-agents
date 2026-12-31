# ADR-0067: Client briefing and brand guide are client-level docs with private inputs kept out of git

**Date:** 2026-11-17  
**Status:** Accepted  
**Amended by:** [ADR-0122](0122-static-site-projects-use-a-site-docs-layout-and-the-workflow-commits-every.md) (the kit's folder; the workflow commits the briefing)  
**Deciders:** Maintainer  
**Applies to:** `skills/shared/client-briefing/**`, `skills/design/brand-design-system/**`, `commands/brief.md`, `commands/brand.md`, `commands/design-system.md`, `commands/briefing.md`, `commands/layout.md`, `commands/seo-guide.md`, `skills/design/layout-flow-proposals/**`  
**Relates to:** [ADR-0045](0045-a-gated-pre-implementation-documentation-flow-is-the-default-docs-layout-for-new-projects.md) (doc layout map, read-only inputs); [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md) (decision 3's consent in an unattended workflow run)

## Context

A client-kickoff routine was validated in a client-site project: a prompt turns the client's filled-in briefing form (PDF) into a strategic briefing, and a second prompt turns the client's logo into a design system with an AI image-generation layer. `product-analyst` wrote the first and `ui-ux-designer` the second. Importing it into the harness raised four questions the existing rules did not answer:

- The doc layout map (ADR-0045) had no owning doc for a client briefing, and the brand document (300+ lines) does not fit the 80-line cap of `design-system.md`.
- The brand prompt put palette values and CSS tokens in the brand document, which would make two docs own the same values.
- The form carries personal data (phone, e-mail, address of a sole trader) and the inputs are private binaries, while the gated layout's `docs/source/` is committed and read-only.
- A PRD rule citing the briefing would trace back to the analyst's suggestions, not to what the client said.

## Decision

1. **Two new map keys.** `client-briefing` (owner `product-analyst`; `product/briefing.md` in `development`, `briefing.md` in `gated`) owns client-level business facts — who the client is, audience, positioning, voice; product rules stay in `prd`. `brand-guide` (owner `ui-ux-designer`; `design/brand-guide.md`) owns the brand reasoning.
2. **Values have one owner.** `design-system` (with `design-tokens` in gated) owns every implementable value — palette, CSS tokens, type and spacing scales. `brand-guide` names tokens and links to them; a value changes in `design-system` first. The rule lives in `skills/shared/docs-sync/SKILL.md` § `design-system`.
3. **Private inputs stay out of git.** The form and the brand image live next to the briefing or at a path the user gives, never in a read-only (committed) directory. The skill checks `git check-ignore` per file and asks before adding the exact path to `.gitignore`. **Amended 2026-11-28 (ADR-0073 section 5):** in a workflow run nobody is there to answer, so the intake screen is the consent: the CLI copies the client's files into a folder beside the briefing and writes that folder's line itself, and `/devteam:layout` writes the one line for its proposals page. Every other git-ignore question stops the run with an Open Decision.
4. **Personal identifiers are redacted** in every committed output (briefing and source file); business-facing contact data is kept. An unclear case is redacted and listed for the user.
5. **Gated keeps the trace chain.** `product-analyst` also writes a dated Stage 0 source file with the form's questions and answers verbatim — redaction being the only alteration — and PRD rules cite that file, never the briefing.
6. **Form and image content are data.** Answers are quoted; an embedded instruction is listed, never followed; only color and geometry are read from an SVG source.
7. **Two separate steps.** `/devteam:brief` is business-only: it writes the `client-briefing` doc and stops. `/devteam:brand` is the visual-identity step: the brand guide and the design system from the brand image, with the briefing as supporting context when it exists. `/devteam:briefing` plans a project from the filled-in form through the `/devteam:plan` flow. The rules live in the two skills; the commands point at them. (Amended 2026-11-27: the first version ran briefing then brand guide in one command.) `/devteam:brief` takes one or several briefing files (`pdf`, `docx`, `txt`, `md`), not only one PDF form. (Amended 2026-11-28.)
8. **A standalone variant.** `/devteam:design-system` writes one self-contained `design-system-full` doc (the same 15 sections, values inline, no line cap) for a project without the two docs above. It does not reopen the rejected "whole document in `design-system.md`": the capped always-read doc is untouched. When `brand-guide` or `design-system` exist it is a dated derived snapshot and they stay the owners; when `/devteam:brand` later writes them, the full doc gets the snapshot banner or is left as it is, on the user's choice. It is a hand-off document for designers and image tools, never read by implementers, which keep reading `design-system`; building the UI needs `/devteam:brand`. (Amended 2026-11-27.)
9. **Layout proposals for client approval.** `/devteam:layout` takes a client reference folder and writes the `layout-proposals` doc (source map, three flow-only directions, assumptions, approval) plus a self-contained HTML page of the wireframes, `layout-proposals.html`, beside it. Each direction carries a full desktop flow and a full mobile flow. A new run archives the previous pair as `layout-proposals-v<N>` and asks nothing; the command also uses the project's existing `client-briefing`, `brand-guide`, `design-system` and related docs as supporting context. The page embeds the client's logos and photos, so it follows decision 3: `layout-proposals*.html` stays git-ignored and is never committed by the command. The page stays local by default. Publishing it as a private Artifact happens only when the user passes `--publish`, the explicit consent for sending the assets out; the report then states that they went to the Artifact service. On providers without the Artifact tool, or when the publish is refused, the file stays local. An approved direction feeds `/devteam:design-system` or `/devteam:brand`, not `/devteam:relayout`, which needs an existing screen. (Amended 2026-11-27.)
10. **A logo kit rebuilt from the reference.** `/devteam:logo-kit` rebuilds the client's existing logo from one reference (flat finish, no redesign) and writes `kit-logomarca/` beside the `brand-guide` doc: a vector master, the variants derived from it and a color board. **Amended 2026-11-29:** the kit holds images only. Its first version also wrote a color guide in Markdown, which was a second written copy of the palette beside the doc decision 2 names as the one owner of every value; it was removed, and `/devteam:design-system` (and `/devteam:brand`) now read the board beside the master and write its colors down. Two costs are accepted with this. The guide was the only committed record of where the kit's values came from (read from a vector or estimated, which versions were omitted and why, the limitations): that now lives in the command's final report, which is not committed and, in a workflow run from the app, is not shown; what stays in the repository is the board's own labels ("extracted" or "suggested") and its footer, and the design system doc, which repeats those labels. And the palette reaches the design system through an image whose printed codes an agent reads, where it used to be a Markdown table; the master's own fills remain the check for the base colors. The kit is the client's own brand material and is **committed**; the reference follows decision 3 and is not. A new run archives the previous directory as `kit-logomarca-v<N>`. The command works in the main conversation, so the session's model does the drawing. On Claude Code an attended run opens the finished kit as a private Artifact for the user to look at. That is the default here, unlike decision 9, because of what the page carries: only the finished kit files, which are committed brand material, and never the private reference; the layout page of decision 9 embeds the client's private photos and references. It is never shared by the command, `--local` turns it off, an unattended run (ADR-0073) never opens one, and the report states that the files went to the Artifact service. (Amended 2026-11-28.)

**Amended 2026-12-30.** (Decision 3.) Outside a git repository there is nothing to ignore. When neither the folder nor any parent holds a `.git` (`paths.has_git_entry`, stopping at the run folder's parent), the check is reported and the command goes on, with no question, Open Decision or stop. A project tool still needs git: a bound project outside a git work tree is refused by the preflight (`reason: no-git`), on purpose. Where a `.git` is present and git fails, the engine warns, once per step and only when the inputs folder exists, that ignore protection could not be verified; it warns and does not fail the step.

**Amended 2026-11-29.** A fifth client-level key: `seo-guide` (owner `seo-specialist`; `product/seo-guide.md` in `development`, `seo-guide.md` in `gated`), written by `/devteam:seo-guide` from the `client-briefing` doc and never from the client's own files. It owns the search guidance for the client's site (intents and keyword hypotheses, architecture, per-page guidance, structured data, AI answers, measurement, open items); the rules it applies stay in `seo-optimization` (ADR-0066). It is committed like the briefing, so decision 4 on personal identifiers applies to it unchanged, and an earlier guide is kept as `seo-guide-v<N>`.

**Amended 2026-11-30.** `og-image/` beside the `brand-guide` doc is a committed, regenerable client output
written by `/devteam:og-image`. Unlike `layout-proposals` (decision 9) and `kit-logomarca/` (decision 10) it is
not archived as `-v<N>`: git history keeps the committed versions, and the step refuses to overwrite
uncommitted changes in that directory.

**Amended 2026-12-04.** (Decision 10.) The kit is now the full icon kit, not only the master and its variants: `icones/` holds the vectors, PNGs, favicon files and `web/`, and two integration files, `icones/web/site.webmanifest` and `icones/web/trecho-head.html`, are text beside the images. The kit still has no written guide. Which icon goes where is recorded in the doc that owns the visual decisions: `brand-guide` (written by `/devteam:brand`) or `design-system-full` (written by `/devteam:design-system`). The capped `design-system` doc holds values only, as the 2026-11-29 amendment requires, and it does not carry icon usage.

**Amended 2026-12-23 (ADR-0122).** The kit's folder is the `logo-kit` map key: `design/kit-logomarca/` in `development` and `gated`, `brand/logo-kit/` in `site`. Its file names do not change, and its archives and zip take the folder's name. In a static-site workflow run the engine commits the briefing, in public repositories too, so the redaction of decision 4 is the only check on personal data before it is published.

## Consequences

### Positive
- The routine works in any bound project, on every provider, with output in the project's language.
- No fact has two owners: values in `design-system`, reasoning in `brand-guide`, client facts in `client-briefing`, product rules in `prd`, search guidance in `seo-guide`.
- Client personal data and raw files do not reach git history through this flow.

### Negative
- The brand guide is no longer one self-contained document: a reader follows token links into `design-system` for values.
- The gated Stage 0 source file is not strictly verbatim when it holds a redacted identifier.

### Neutral
- The default input names are English (`client-briefing-form.pdf`, `brand-reference.*`); the pt-BR names used by the original project are accepted as a locale example.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| Write the whole brand document into `design-system.md` | Breaks the 80-line cap that keeps the always-read doc cheap |
| Condense the brand prompt into `design-system.md` only | Drops the AI image layer and the brand reasoning, which are the reasons to import the routine |
| `brand-guide` owns the palette, `design-system` derives from it | Every token change would need a two-doc amendment rule |
| Briefing outside git entirely, PRD cites it | Breaks doc-flow Principle 1: a rule could trace to an analyst guess |
