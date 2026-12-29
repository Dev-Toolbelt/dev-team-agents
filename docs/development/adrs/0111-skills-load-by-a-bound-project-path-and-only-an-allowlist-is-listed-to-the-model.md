# ADR-0111: Skills load by a bound-project path on every provider, only an allowlist is listed to the model, and Claude Code gets a read grant on the linked core

**Date:** 2026-12-15
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Relates to:** [ADR-0020](0020-the-cli-manages-the-providers-global-skill-directories.md), [ADR-0022](0022-delegated-provider-installers-own-files-not-directories.md), [ADR-0040](0040-provenance-and-content-hash-for-skills-installed-into-the-providers-global-skill-directories.md), [ADR-0047](0047-third-party-skills-are-vendored-apart-from-the-framework-s-own-and-pinned-by-commit-and-content-hash.md), [ADR-0093](0093-a-workflow-s-project-step-writes-the-framework-instruction-blocks-from-shipped.md)
**Amended by:** [ADR-0137](0137-codex-sandbox-read-access-to-the-devteam-harness-on-windows-is-probed-before-a.md) (decision 6: `devteam store access --repair` grants Codex's sandbox group read access to `core` on Windows; this is not a bind grant)
**Applies to:** `scripts/lib/devteam/bind.py`, `scripts/lib/devteam/doctor.py`, `scripts/lib/devteam/claude_grant.py`, `scripts/lib/render_provider.py`, `scripts/install-opencode.sh`, `scripts/install-codex.sh`, `helpers/skill-listing.py`, `helpers/skill-listing.json`, `helpers/agent-lint.sh`

## Context

Agent bodies said `Load skills/<cat>/<name>/SKILL.md`. That path did not exist in a bound project:
a link or copy bind had no skills folder under `.dev-team-agents/`, and the provider folders use
other layouts (`.claude/skills/<name>/`, `.codex/skills/dev-team-agents/<cat>/<name>/`). About 35%
of `security-specialist`'s skill reads failed for that reason, and only 6-53% of spans per agent
loaded any devteam skill.

The model-visible skill listing carried 183 devteam entries (about 2.5K tokens per span), while
only 32 skills were invoked through the Skill tool in the measured window. Every other load
happens by path from an agent, command or skill.

Claude Code judges a Read by a link's target. In a `link` bind the skills resolve into the store's
`core/versions/`, outside the project, so path loads were refused once the path itself was fixed.

## Decision

1. **One path on every provider (D1).** Every skill reference in agents, commands, skills,
   templates, hooks and the renderer is written `.dev-team-agents/skills/<cat>/<name>/...`. Bind
   adds `skills` to the runtime trees it links or copies, so the path resolves in link, copy and
   vendored binds for every provider in `ALL_PROVIDERS`. The opencode and Codex preambles point at
   the same path. `devteam doctor` reports any agent or command skill path that does not resolve.
2. **Listing by allowlist (cut 1).** `helpers/skill-listing.json` names the listed skills: those
   invoked through the Skill tool, the user-invocable ones and the "always" loads of the agents. Every
   other framework skill carries `disable-model-invocation: true` in its frontmatter (Claude Code,
   opencode) and an `agents/openai.yaml` with `allow_implicit_invocation: false` (Codex). The file
   stays in place, so a load by path still works. `helpers/skill-listing.py` generates both markers.
   Vendored third-party skills are never marked, so their ADR-0047 hashes stay valid. `agent-lint`
   fails on a missing marker, on a name-only reference to a hidden skill, and on a hidden skill no
   agent or command names by path.
3. **Claude read grant.** A `link` bind with Claude selected adds `core/versions` (nothing else) to
   `permissions.additionalDirectories` in the checkout's `.claude/settings.local.json`, and an `Edit`
   deny on the same directory, in one atomic write. No deny rule, no grant, and none while git tracks that file. `claude_grant.py` is the
   only writer; it records its own entries in the bind manifest (`claude_read_grant`), never claims
   an entry it did not add, and removes its entries on that checkout's `unbind`, on a change to a mode other than
   `link`, and when Claude is deselected. Run folders, opencode and Codex get no grant.

**Amended 2026-12-29.** The sentence "Run folders, opencode and Codex get no grant" in decision 3 concerns the Claude settings grant that a bind writes. It does not cover Codex on Windows. `devteam store access --repair` can add a read grant for Codex's sandbox group on `core` (ADR-0137, decision 6). That command is run by hand only: no bind, sync, update or workflow calls it.

### The Edit deny is not a sandbox

Measured on Claude Code 2.1.347, the deny stops Write, Edit, a Write through a project link, a
Write under `bypassPermissions`, a shell redirect and `touch`. With Bash allowed, an interpreter
command such as `python3 -c "open(path, 'w')"` still writes into `core/versions`. The deny guards
against accidental edits by tools, not against a determined process. The store's version
directories are replaced on update, and their integrity is not asserted by this grant.

## ADR-0093 check

8d3a1b2 rewrote the in-file references in `setup-health-check/references/checks-list.md` and
`fix-patterns.md` to `.dev-team-agents/skills/...`. ADR-0093 still holds unchanged: its
`**Applies to:**` globs are repo paths and still match; its `skills/shared/auto-routing/SKILL.md`
names the source file the CLI extracts from the core tree (`instruction_setup.ROUTING_SKILL`),
which the rewrite did not touch; and the health check, which runs inside a bound project, now
reads the routing template through a path that resolves there, with the provider folders kept as
fallbacks in `SKILL_CANDIDATES`.

## Consequences

**Positive:** skill loads stop failing for path reasons on all three providers; the listing drops
by about 2.5K tokens per span; the doctor and the lint catch regressions.

**Negative:** a hidden skill can no longer be found by the model from its description alone. Every
use needs a path reference, which the lint enforces.

**Risks:** an allowlist that drifts from real use hides a skill a user expected to see.
Mitigation: the allowlist is one JSON file, reviewed against observed Skill-tool use; tests iterate
`ALL_PROVIDERS` for link and copy binds. The read grant widens what Claude Code may read to every
installed core version on the machine; those are framework files, not user data.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| One managed "resolve this path" rule in each instruction file | Relies on the model translating every path; a rewrite at source is checkable |
| Removing hidden skills from provider skill directories | Breaks path loads on providers that read skills only from there |
| Grant read access to the whole store | Exposes machine-local data and credentials references; `core/versions` is enough |
