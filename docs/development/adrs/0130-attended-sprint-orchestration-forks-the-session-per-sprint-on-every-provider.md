# ADR-0130: Attended sprint orchestration forks the session per sprint on every provider

**Date:** 2026-12-26
**Status:** Accepted
**Deciders:** user, dev-team-agents maintainers
**Amends:** [ADR-0061](0061-the-sprint-is-the-isolation-unit-and-independent-sprints-run-in-parallel.md) (native fork mode)
**Amended by:** [ADR-0135](0135-one-autopilot-consent-reaches-forked-sprint-sessions-through-one-use-grants.md) (one-use grants for forks on Autopilot, disabled on every surface; on Autopilot a dependent sprint builds on its predecessor's branch without a separate yes for that merge, while every merge into the base still needs its own)
**Relates to:** [ADR-0089](0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md) (Autopilot), [ADR-0044](0044-the-sprint-backlog-is-read-as-a-graph-by-the-cli-with-machine-local-expiring-claims-and-a-post-compaction-prime.md) (graph and claims), [ADR-0014](0014-store-schemas-as-the-normative-write-gate-and-the-json-contract-deprecation-policy.md) (additive JSON)
**Applies to:** `skills/shared/sprint-orchestration/**`, `commands/sprint.md`

## Context

ADR-0061 gained a native-fork mode in which the root session schedules sprints and each one runs in
a forked conversation. It exists for Codex Desktop only. It admits a child after hook receipts, a
recorded lineage and a synchronous consent answer. The tested Codex Desktop delivered neither the
hooks nor that answer, so the mode has never run end to end.

The user then got the same result on Claude Desktop with plain instructions. The session created a
worktree per piece of work, forked itself once per piece with a written brief, answered the
children's questions, and kept merge and push for itself. The user asked for this to be what an
orchestrated sprint request does on every provider, with forks titled `Sprint <n>: <sprint name>`.

## Decision

1. **Attended is the default mode of an orchestrated request, on every provider.** The parent
   prepares the worktrees, forks the session once per sprint where the surface can fork (point 7),
   supervises, and merges. It needs no hook receipt or admission record.
2. **The admission machinery stays for unattended Codex runs only**, unchanged. An unattended fork
   still fails closed.
3. **The user's presence replaces the machine checks.** Naming the sprints is the consent to start
   their forks, after the table is shown. Other ready sprints join when the request asks for them;
   otherwise the parent asks once. Every merge needs its own yes. Children commit only locally.
4. **The parent creates the worktrees**, not the provider. That is what worked, and provider
   worktree features differ in path, branch and base.
5. **The CLI computes the title** as `session_title` in `backlog graph --json`. It is always
   `Sprint <n>: <sprint name>`, with no scope added even when a run mixes scopes. Titles may repeat,
   so they never identify a child.
6. **No new state store.** Resume rebuilds from Git, claims, the graph and the session list.
7. **A surface that cannot fork asks before falling back.** It never switches silently. Handing over
   the commands stays within ADR-0058 because the user picks that option after a failed or unavailable fork.
8. **A merged fork is archived, never deleted.** The parent archives the child session after its merge
   is confirmed, with no second question: the merge question announces it. The conversation is kept. A
   session whose folder is a worktree another session uses stays open, since archiving may delete it.

Exact fields and rules are in the [contract](../../specs/sprint-orchestration-contract.md).

## Provider parity

All providers get the same request forms, table, title, brief and merge rules. The fork calls differ
by surface and are kept in one reference file.

| Surface | State on 2026-12-26 |
|---|---|
| Claude Desktop | Fork, title, nesting, messages both ways and a wake-up after each child turn observed. No finished sprint was seen merged |
| Codex Desktop | Same-directory fork observed; the whole attended flow is not |
| Claude CLI, opencode | Fork from the agent's shell, title, commit in the worktree and answers to the same child observed. The Claude CLI commit came from a child in `auto`, not in the prompting mode now required. No finished sprint was seen merged |
| Codex CLI | Unavailable. The launch fails inside the sandbox, and a headless child cannot commit because `.git` stays read-only. The session asks how to continue |

The [probe record](../sprint-fork-provider-probes.md) is updated as surfaces are checked. This
table changes only when what a surface supports changes.

## Consequences

**Positive:** the requested flow does not wait for host hooks; there is one flow to learn; the title
is the same everywhere and can be tested.

**Negative:**

- An attended fork has no hook-verified identity, one-use admission or tamper-resistant merge
  receipt. Claims, Git checks and a yes per merge are weaker against a misbehaving child.
- The write boundary of a child is an instruction. The parent detects a stray write in the shared
  checkout and cannot prevent it.
- Each fork copies the whole conversation, so a long parent multiplies token use.
- Two code paths remain for Codex until the unattended one is proven or retired.

**Risks:**

- The Codex CLI gets the same request, table and merge rules, but not the fork, until its sandbox lets
  a child commit. No permission or sandbox bypass flag is added to get there.
- A CLI fork may run in a broader permission mode than its parent. The Claude CLI launch states the
  prompting mode explicitly, so a child waits at prompts the user answers by attaching to it. An
  opencode child's permissions were never compared with its parent's; the user is told before the
  first fork.

## Amendment — 2026-12-27: several sprints fork by default

> Stage 1 of the approved plan `docs/development/plan-sprint-forks-on-autopilot.md` amends decisions
> 3 and 7 above. It changes routing and the shipped default only: no authorization and no Python
> behavior change.

- The shipped `sprint_execution_strategy` default is `native-forks` (it was `worktree`). A stored
  value keeps its meaning and is never rewritten.
- A key stored in neither the project nor the global layer resolves to the shipped default, so a
  project bound earlier moves to `native-forks` once it syncs to the new version. A v2 preferences
  file holding `worktree`, which its installer or session-start backfill wrote, counts as stored.
  `devteam prefs set sprint_execution_strategy worktree` keeps the previous behavior; other projects
  pick a global value up at their next `devteam sync`, and a value stored in a project wins over it.
- A request that selects two or more sprints forks one sprint per fork: `<scope> --all`, several
  numbers or paths, or plain language naming several sprints. One sprint runs in the session unless
  `--orchestrate` asks for a fork, and `--orchestrate` with one sprint forks it. A stored `worktree`
  strategy keeps the in-session flow, and `<scope> --all` under it keeps its current behavior.
- Interim question. While no surface is enabled for forks on Autopilot, a request that selects forks
  without `--attended`, `--orchestrate` or words saying the user is present asks once: forks with the user present, run
  the sprints in this session on Autopilot, or stop. The question exists because a fork is another
  session, and the active run's guard covers only the session that started the run. Forks never run
  on Autopilot in this stage.
- The route table and the question live in `skills/shared/sprint-orchestration/SKILL.md`, and
  `commands/sprint.md` points there.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| Extend the admission machinery to every provider | It would block attended work on receipts hosts may not deliver |
| Relax the admission machinery for everyone | An unattended child could start on prompt text alone, against ADR-0089 |
| A `devteam` command that launches forks | The desktop apps fork through host tools a CLI cannot call |
| Add the scope to the title when a run mixes scopes | The user fixed the format; the parent's table shows the scope |
