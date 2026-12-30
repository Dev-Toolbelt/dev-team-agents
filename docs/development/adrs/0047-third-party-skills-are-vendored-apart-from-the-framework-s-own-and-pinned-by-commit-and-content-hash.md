# ADR-0047: Third-party skills are vendored apart from the framework's own and pinned by commit and content hash

**Date:** 2026-10-25  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Applies to:** `skills/third-party/**`, `helpers/third-party-skills.py`, `skills/design/third-party-design-skills/SKILL.md`, `skills/shared/third-party-writing-skills/SKILL.md`, `skills/security/third-party-security-skills/SKILL.md`, `skills/architecture/third-party-web-skills/SKILL.md`, `scripts/hooks/pre-tool-use/03c-modern-web-guidance-guard.sh`, `.claude/skills/design-reference/SKILL.md`, `tests/test_third_party_skills.py`  
**Relates to:** [ADR-0020](0020-the-cli-manages-the-providers-global-skill-directories.md) (user-level skills), [ADR-0040](0040-provenance-and-content-hash-for-skills-installed-into-the-providers-global-skill-directories.md) (content hash)

## Context

The design and writing agents should be able to use well-known community skills (`ui-ux-pro-max`, `impeccable`, `emil-design-eng`, `stop-slop`) so their output improves. Those skills are written and maintained elsewhere, under their own licenses, and carry scripts and data beside their `SKILL.md`. Mixing them into the framework's categories would put upstream text under authoring rules it cannot follow (95-character description, 500-line body, `name`/`description`-only frontmatter) and would let a contributor edit them in place, after which nobody can tell what upstream shipped.

`devteam skills install` (ADR-0020) already installs skills, but into the user's home directories on one machine. That does not reach every bound project, nor the agents the framework ships.

## Decision

1. **Third-party skills live in `skills/third-party/<name>/`**, a category of their own, with the upstream folder copied unchanged plus its license files. Nothing else goes there.
2. **`skills/third-party/sources.json` pins each one**: repository, full 40-character commit, path inside the repository (`.` when the repository root is the skill), optional `exclude` globs, SPDX license, license files, and a `sha256` over the vendored tree (per file, sorted by relative POSIX path: path, NUL, exec flag, NUL, content hash; a symlink anywhere is an error).
3. **`helpers/third-party-skills.py` is the only writer.** `sync` validates the manifest entry, streams the pinned commit's tarball with caps on the whole decompressed archive, extracts only the skill's path (minus `exclude`) and its license files with their exec bit, refuses links, absolute or `..` members, license-file collisions and oversized trees, swaps the folder in by rename, and records the hash per skill; it refuses to overwrite a tree whose hash no longer matches unless `--force`. `verify` is offline and runs in the test suite (`tests/test_third_party_skills.py`). Updating a skill means changing the commit and running `sync`, in a reviewed change.
4. **Authoring lints exempt the category** from the checks upstream text cannot meet — non-canonical frontmatter keys, description budget, size limit — and keep the ones a provider depends on: required `name`/`description`, `name` equal to the directory, and global name uniqueness. The orphan scan counts a third-party skill as referenced when a framework skill names it.
5. **Agents reach them through one framework routing skill per category**, which routes by task, maps each provider's path, and limits what their executables may do. Design: `skills/design/third-party-design-skills/SKILL.md`, loaded by `ui-ux-designer`, `frontend-developer` and `frontend-reviewer`; `qa-specialist` and `frontend-test-specialist` read only its `break-ui` row, for worst-case UI data (amended 2026-11-27). Writing: `skills/shared/third-party-writing-skills/SKILL.md`, loaded by `technical-writer` and the PR Comment Gate in `pr-review`; it also lists the upstream rules that do not apply here. Project rules and the framework's own skills still win.
6. **No vendored executable may download or install anything.** A skill whose tools fetch and run code this repository cannot pin ships without those tools (`exclude`). `impeccable` therefore ships as instructions only: its `scripts/` launcher downloads an engine binary verified only against a checksum from the same release, caches it in `~/.impeccable/bin/`, and honours a download-base override. The skill's own "Launcher unavailable" path covers its design playbooks; the automated detector, critique history and live mode are lost.
7. **A project's own copy wins.** When a bound project already has a real `.claude/skills/<name>` for a third-party skill, bind keeps it, writes no framework link there, does not claim it in the manifest, and warns; `migrate` never treats it as a v2 copy (v2 never shipped this category). A collision with a framework skill's name is still refused.
8. **Delivery needs no provider-specific code.** The existing two-level skill layout already links each skill folder on Claude Code and the whole `skills/` tree on opencode and Codex; the test iterates `ALL_PROVIDERS` and checks that every file arrives.

## Consequences

### Positive
- Upstream content stays byte-for-byte reviewable, and any edit made outside `sync` fails `verify`.
- Every bound project, on every provider, receives the same pinned version, unless it carries its own copy (Decision 7).
- License attribution travels with each skill.

### Negative
- The package grows by about 6 MB, most of it `ui-ux-pro-max` data.
- `impeccable` loses its automated scan, critique history and live mode.
- The routing skill is advisory when a provider invokes a vendored skill directly by its description, without loading the routing skill. Decision 6 is what keeps that safe: no shipped executable can download or install code. Vendored text may still suggest it (`impeccable` mentions `npx impeccable update`); the routing skill forbids it, and the provider's permission prompt is the remaining guard when the routing skill is not loaded.
- On Claude Code a personal skill of the same name (`~/.claude/skills/<name>`) takes precedence over the project's, so the pinned version is not the one that runs there.
- The first `sync` of a pin trusts what codeload serves for that commit; the hash protects every run after it, and the diff review in the update procedure is the check on the first.
- Upstream fixes arrive only when a maintainer bumps the commit.

### Neutral
- Removing a vendored skill, or bumping a pin where upstream renames or drops one, follows the Immutability Contract: one minor version with a deprecation warning first.
- `skills/design/frontend-design` predates this category and stays where it is.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Put them in `skills/design/` with the framework's skills | Subjects upstream text to authoring rules it cannot meet, and hides what was not written here |
| Install per project through the CLI at bind time | Network at bind, a new command and a `--json` surface, and the framework's agents could not rely on the skills being present |
| Git submodules | Pulls whole upstream repositories, adds a clone step to every packaging path, and does not pin content beyond the commit |

> **Amendment (2026-10-29) — a writing category, a repository-root skill, and suspended upstream rules.**
> `stop-slop` is the first vendored skill outside design, so Decision 5 now names one routing skill
> per category, and the writing one is `skills/shared/third-party-writing-skills/SKILL.md`. Its
> upstream repository is the skill itself, so Decision 2 accepts `path: "."`. That extracts the whole
> repository minus `exclude`, a deny-list: whoever bumps the pin lists every new non-skill top-level
> file in `exclude` and reviews the vendored diff. A routing skill may also suspend upstream rules
> that clash with formats the framework fixes; the writing routing skill does so for absolutes,
> blanket adverb and passive bans, Wh- openers, em dashes and the two-items rule.

> **Amendment (2026-11-04) — content that conflicts with the framework's rules is adapted, not vendored.**
> Decision 6 lets a skill ship without its scripts, so networked scripts alone are not a reason to
> refuse one. A skill is not vendored when its *knowledge* conflicts with the framework's
> primary-source rules (invented scores, unsourced numeric targets, practices a primary source calls
> unnecessary or counterproductive): agents would load it as authority. Its verified facts are
> rewritten into the framework's own skill instead, and the rejected claims are listed there. First
> case: four SEO skill repositories (AgriciDaniel/claude-seo, AgriciDaniel/claude-blog,
> coreyhaines31/marketingskills, zubair-trabzada/geo-seo-claude) adapted into
> `skills/design/seo-optimization/`, whose *Rejected third-party claims* table records what was
> left out.

> **Amendment (2026-11-06) — a security category, and a skill whose full workflow runs only from the main conversation.**
> `security-audit` (cloudflare/security-audit-skill) is the first vendored security skill; its routing
> skill is `skills/security/third-party-security-skills/SKILL.md`, loaded by `security-specialist`.
> Its two Node validators read local files and use no network, so Decision 6 keeps them; they run only
> with a `node` already on `PATH`, never through `npx`, and their upstream tests are excluded. Its
> full audit mode spawns hunters and independent verifiers, so that mode runs only with the main
> conversation as the parent (`/devteam:security`), every upstream agent role mapped to a read-only
> `security-specialist` spawn that returns text while the parent writes and runs target code.
> Outside a full audit's hunter or verifier role, a spawned agent uses the skill as guidance only, by
> framework rule rather than by provider capability. The full audit mode has not yet been run end to
> end on any provider; the same rules hold on all three, with waves batched under any cap on parallel
> agents. Because the skill's own description would start its workflow directly, the
> `security-specialist` row of the instruction-file routing section (`skills/shared/auto-routing/SKILL.md`)
> sends a full or end-to-end audit, pen test or audit report to the `security` command. The
> `devteam:routing v3` marker is unchanged, and nothing rewrites an existing v3 section (setup only
> appends it; the health check migrates only the pre-v3 form), so a project bound before this change
> gets the row only when its section is merged by hand.
>
> **Note (2026-11-10):** ADR-0065 bumps the marker to v4, and the health check now upgrades an unedited v3 section in place, which brings in this row.
>
> **Amendment (2026-11-15) — a web platform category, and a guard hook for a skill whose own text starts a download.**
> `modern-web-guidance` (GoogleChrome/modern-web-guidance, Apache-2.0) is the first vendored web
> platform skill; its routing skill is `skills/architecture/third-party-web-skills/SKILL.md`, loaded
> by `frontend-developer`, `frontend-reviewer` and `security-specialist`. Upstream is a library of
> guides driven by a command-line tool (`npx -y modern-web-guidance@latest search|retrieve`) that is
> published on npm only, is fetched unpinned on every run, and reports the agent name, guide ids and
> search queries to its publisher unless `DISABLE_TELEMETRY=1` is set. Decision 6 keeps it out: only
> `SKILL.md`, `guides/` and the license are vendored, and the routing skill replaces `search` and
> `retrieve` with a directory listing and a file read (a guide id is its file name; a test keeps ids
> unique). The upstream `SKILL.md` must stay unedited and its description, indexed by every
> provider, calls the tool mandatory for all web work, so a rule in the routing skill does not reach
> an agent that never loads it. The refusal is therefore a hook,
> `scripts/hooks/pre-tool-use/03c-modern-web-guidance-guard.sh`, shared by the three providers: it
> refuses a package runner executing the tool, a package manager installing it, and the installed
> binary, with no bypass variable. This is the first vendored skill with a guard of its own; add one
> only when a skill's unedited text would start a download or a run on its own. The instruction-file
> routing section and its marker are unchanged. Upstream also gates Origin Trial and single-engine
> guides behind the tool; here the routing skill's § Browser Support asks the user instead. Baseline
> statuses in the guides are those of the pinned commit and age with it: bumping the pin is the
> update path. The `chrome-extensions` skill of the same repository is not vendored.
>
> This amends the third Negative consequence: for a skill that has a guard hook, the hook, not the
> provider's permission prompt, is the remaining guard when the routing skill is not loaded. The
> guard is a hygiene gate that matches at command position and fails open (see the hook's header),
> not a sandbox. It outranks project rules by design, like ADR-0059: a bound project that wants the
> tool has its user run it in their own terminal. The telemetry description comes from the upstream
> README at the pinned commit (§ Telemetry & Privacy), not from the vendored files, and the package
> is fetched as `@latest`, so what it sends can change between versions. Guides also show remote
> scripts loaded unpinned from a CDN; the routing skill treats each as a new dependency that needs
> the user's approval, an exact version and an integrity hash.
>
> **Amendment (2026-12-29) — deprecating and removing a vendored skill.**
> A vendored folder is never edited, so it carries no deprecation notice. The notice lives in the
> category's routing skill, `skills/third-party/README.md`, both root READMEs and the changelog.
> Known limit: someone who invokes the skill directly by name does not see it.
>
> A vendored skill whose replacement already ships may be removed in a minor, marked BREAKING, one
> minor after its deprecation. The Neutral consequence above sets the warning period and still
> holds; it does not name the version bump. `CLAUDE-md/versioning.md` does: removing a skill is a
> major. This amendment is an exception to that row for this one case. Removing a framework skill or
> an agent, or a vendored skill with no shipped replacement, is still a major.
>
> First case: `review-animations` and `animation-performance`, deprecated in 2.63.0 in favor of
> `improve-animations` (modes `review` and `performance`), are removed in 2.64.0.
>
> `improve-animations` has modes that edit code, and the model can start it from its description
> alone. The per-role limits in the routing skill are guidance, not a technical block, consistent
> with the third Negative consequence.
>
> In the same change, GSAP and rendered-motion (video and GIF) knowledge was adapted under the
> 2026-11-04 amendment instead of vendored, into
> `skills/architecture/frontend-patterns/references/gsap.md` and `rendered-motion.md`.
>
> **Amendment (2026-12-29) — outside design references are rewritten, never vendored.**
> A contributor-only command, `/design-reference` (`.claude/skills/design-reference/SKILL.md`),
> evaluates any outside reference (for example a video, link, image, repository, PDF or folder) for
> design and frontend work. In that flow no third-party skill is vendored, whatever its license, permissive ones included. Useful
> facts and ideas are rewritten as original text in the framework's own skills, improving an existing
> skill before creating a new one. An agent that did not write the text then compares it with the
> source.
>
> The maintainer wants full rights over the content he ships. The framework's own skills stay the
> source of truth when a reference conflicts with them.
>
> This goes further than the 2026-11-04 amendment, which adapts a skill only when its knowledge
> conflicts with the framework's rules. In this flow, adaptation is the rule even without a conflict.
>
> Cost: upstream fixes to adapted content no longer arrive by a pin bump; someone has to notice them
> and rewrite again. Original wording lowers copyright risk but is not legal clearance.
>
> Skills already vendored stay as they are, and Decisions 1-3 still govern their pins. Vendoring
> outside this flow remains possible only as a separate, explicit decision by the user.
