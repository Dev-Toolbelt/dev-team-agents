# ADR-0126: The local environment catalog lives in project.json

**Date:** 2026-12-25
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Applies to:** `scripts/lib/devteam/environment.py`, `scripts/lib/devteam/project.py`, `skills/devops/local-environment/SKILL.md`, `commands/up.md`, `commands/down.md`

Amends [ADR-0032](0032-bind-writes-provider-native-ask-rules-for-integration-writes.md), [ADR-0081](0081-devteam-docker-attributes-compose-stacks-to-bound-checkouts-by-label-and-never-acts-on-what-it-cannot-attribute.md) and [ADR-0085](0085-compose-files-outside-the-project-root-are-mapped-in-project-json-and-stacks-are-attributed-to-the-deepest-containing-checkout.md).

## Context

`/devteam:up` and `/devteam:down` read the docs, manifests and wrappers of a project on every run to find
out how it starts and stops. The answer rarely changes, and the search costs tokens and time each time.
Other flows that need the environment (the Visual Check Gate, the layout capture, `release-qa`) repeat it.

ADR-0081 § 5 decided that no state is recorded, because a record of what is running goes stale the moment
someone stops a container by hand. How the project runs is a different kind of fact: it is written in the
project's own files, it is the same for every teammate, and a change in it can be detected.

## Decision

1. **The catalog is the `environment` key of the committed `project.json`.** It holds the modes (`docker`,
   `local`), their ordered steps and stop commands, and the source file of each. It is committed topology,
   as `docker.compose_files` is (ADR-0085). The key is additive, so the schema number does not change.
2. **It is data, never permission.** A catalog that arrives with a clone or a pull authorizes nothing.
   What this machine approved is a separate, machine-local record ([ADR-0127](0127-remembered-environment-approvals-are-captured-by-a-hook-and-bound-to-what-runs.md)).
3. **It never says what is running.** No PID, container name or compose project name is stored. Every stop
   still derives its targets from live state, so ADR-0081 § 5 holds for running stacks.
4. **Staleness is detected by content.** Each source has a fingerprint of the part that matters: code
   blocks of a Markdown file, `scripts` of a `package.json`, the whole of any other run file. A compose file
   is checked for presence only, because the approval binds its content. A changed, removed or new root file
   makes the catalog `drifted`, and then only the difference is read again.
5. **The CLI validates and writes it.** `devteam environment record` refuses secrets, multi-line or
   invisible text and any path outside the checkout, and computes the fingerprints itself. It never commits.
   It takes the lock `docker map` takes, and it has an ask rule on every provider, since it writes a
   committed file. The rules are in `docs/specs/local-environment-catalog-contract.md`.
6. **It is recorded after a run that worked**, not after a discovery: a first `up` that passed its health
   check, or a first `down`.

## Consequences

### Positive
- Later runs read one JSON key instead of the docs, and every flow uses the same answer.
- A teammate who pulls the committed catalog skips the discovery too.

### Negative
- `project.json` appears as an uncommitted change after the first `up`, and the user is told so.
- A manifest added later in a nested folder is not detected; `/devteam:up refresh` covers it.
- Commands from the project's docs now sit in a second committed place, which can lag until the next run.

### Neutral
- Projects without `devteam` on `PATH` keep today's flow and catalog nothing.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| A new committed file | A second project file to bind, migrate and explain, for one key's worth of data |
| A machine-local catalog | Every teammate and every machine would repeat the discovery |
| Timestamps or a time limit instead of fingerprints | They expire a correct catalog and keep a wrong one |
| Recording what is running | Goes stale by hand-stopped processes; the reason ADR-0081 § 5 refused it |
