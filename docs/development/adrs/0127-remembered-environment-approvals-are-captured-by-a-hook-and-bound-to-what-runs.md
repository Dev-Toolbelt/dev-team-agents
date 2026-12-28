# ADR-0127: Remembered environment approvals are captured by a hook and bound to what runs

**Date:** 2026-12-25
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Applies to:** `scripts/lib/devteam/environment.py`, `scripts/lib/devteam/docker.py`, `scripts/hooks/post-tool-use/06c-environment-approval.sh`, `scripts/lib/autopilot_guard.py`, `opencode/plugin/dev-team-agents.ts`, `skills/devops/local-environment/SKILL.md`, `skills/devops/docker-dev/SKILL.md`

Amends [ADR-0081](0081-devteam-docker-attributes-compose-stacks-to-bound-checkouts-by-label-and-never-acts-on-what-it-cannot-attribute.md) and [ADR-0089](0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md). Amended by [ADR-0132](0132-powershell-is-read-by-the-shell-guards-on-every-provider-as-a-second-reading-of.md) (the guards also read PowerShell). Builds on [ADR-0126](0126-the-local-environment-catalog-lives-in-project-json.md).

## Context

`/devteam:up` and `/devteam:down` ask before every run, even when nothing changed since the user last said
yes. The question exists because a README or a Makefile is input that can carry an unsafe command, so it
cannot just be dropped: a catalog pulled from a remote would then run by itself.

Sub-agents have the opposite problem. `docker-dev` tells them to start stopped containers with a raw
`docker compose up -d`, which skips attribution, the risk list and the provider's ask rule.

## Decision

1. **An approval belongs to this machine and one checkout.** It lives in `environment-approvals.json` in
   the project's machine-local state and is never committed. Start and stop are approved apart. Each entry
   carries this machine's id, so a copied record approves nothing elsewhere.
2. **It is bound to a digest of what would run**: the commands and folders, the scripts or Makefile they
   reach, and for compose the evaluated configuration, reused volumes, published ports and Dockerfiles.
   A compose stop binds the configuration as a start does, since a provider or a `pre_stop` hook in it runs
   on `down`. Any difference makes the approval stop matching. A `make` command that reaches Docker Compose is
   never remembered: make gives compose an environment of its own. Commands whose reach cannot be read, such as a shell
   script or a Makefile with `$(shell …)`, always ask.
3. **Only a PostToolUse hook stores it, from the user's own answer.** The CLI writes the option text and a
   pending request that lasts 30 minutes; the hook accepts an answer whose label and text match it exactly,
   and never one from a sub-agent. No CLI command grants an approval. This is the pattern of ADR-0089 § 5.
4. **Three compose flags may be covered once shown**: `reuses_volumes`, `all_interfaces_port` and `build`.
   Every other flag asks every time, and removing data can never be remembered.
5. **The provider's prompt stays.** The ask rules on `devteam docker up --apply`, `down` and `stop` do not
   change. On those paths the approval removes our question, and the provider still asks once.
6. **A sub-agent may start a plain compose stack, and nothing else.** The catalog must be fresh, its Docker
   start a single plain `docker compose up -d` with no wrapper or setup step, the preview free of refusals
   and conflicts, and its risk list empty or covered by the user's stored approval. It runs only
   `devteam docker up --apply` with the previewed digest. It never stops, restarts, cleans or approves; a
   denied prompt is a "no".
7. **`docker up --apply` is serialized per compose project.** A second call gets `up_in_progress` (exit 4)
   and starts nothing, so two sub-agents cannot start one stack at the same time.

### What is enforced, and by what

| Enforced by code | Only skill prose |
|---|---|
| No CLI command grants an approval | The agent prints the commands it is about to run |
| The hook stores only an exact option the user picked | The agent calls `show` right before running, and runs exactly those commands |
| A bound change makes the approval stop matching | The agent asks when `ask` is not empty |
| `docker up --apply` refuses a changed configuration and a second simultaneous start | The agent does not run `make up` or raw compose directly |
| The provider's ask rules on the Docker writes | The limits on what a sub-agent may start |

The approval skips a question. It is not a permission system: an agent that ignores the skill can run a
command without it. The guard against writing the record directly is best effort, with the limits ADR-0089
states: it does not stop a determined process of the same OS account.

The hook's own route is best effort too. The guard does not refuse `post-tool-use.sh` fed a payload by a shell
command, or a script file that imports the capture; autopilot consent has the same limit.

### What the approval does not bind

Application code, its configuration files, the `.env` values a native command reads, installed
dependencies, the files a Dockerfile copies in, and what a mutable image tag points to. A change in only
those runs without a new question. The question asked before this decision did not show them either, but it did put a person in
front of each run.

## Consequences

### Positive
- An unchanged project starts and stops without a question of ours.
- A pulled change to a command, script, Makefile, compose file or Dockerfile brings the question back.
- Sub-agents stop using raw compose, so attribution, risks and the ask rule apply to them.

### Negative
- The user answers more than once at first: the catalog does not exist on the first run, and a stack
  started again after its first `down` shows `reuses_volumes` for the first time.
- Where the answer cannot be captured, nothing is remembered and every run asks: a session with no question
  tool, Codex Desktop's asynchronous question when it returns before the answer, and an answer that arrives
  only as text while the option text holds a double quote.
- `launch.json`, runner configuration and Makefile parsing add code whose failure mode is to ask.

### Neutral
- The opencode plugin must send `parent_id` with a question's answer; without it a sub-agent's answer could
  not be told from the user's session. When the plugin cannot establish whether a session has a parent, it
  sends `parent_unresolved`; when it knows there is none, `parent_known`. An opencode answer without
  `parent_known` is not remembered, which covers a plugin older than this decision.
- During an autopilot run a Docker start still meets the provider's prompt and is denied, so the pre-flight
  asks for the environment to be up first.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep the approval in `project.json` | A clone or a pull would carry someone else's consent |
| A CLI command that grants it | An agent could approve itself |
| Bind only the command text | `make up` stays the same while its recipe changes |
| Bind the whole working tree | Every code edit would bring the question back |
| Relax the provider's ask rules | The user decided to keep them; they are the only check outside the skill |
| Let sub-agents start anything approved | Wrappers and setup steps run code whose effect the preview cannot show |
