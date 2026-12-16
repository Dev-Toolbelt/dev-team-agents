# ADR-0099: Every interactive compaction records a structured session checkpoint

**Date:** 2026-12-12

**Status:** Accepted; amended by ADR-0109

**Deciders:** project maintainer, software-architect

**Applies to:** `scripts/hooks/pre-compact.sh`, `scripts/hooks/session-start.sh`, `scripts/hooks/lib/session-summary-*`, `scripts/hooks/lib/codex-compact-checkpoint*`, `opencode/plugin/dev-team-agents.ts`, `skills/shared/project-context/SKILL.md`, `templates/instruction-blocks/pre-compact-auto-summary.md`

**Relates to:** [ADR-0013](0013-portable-and-machine-local-split-of-the-data-store.md), [ADR-0044](0044-the-sprint-backlog-is-read-as-a-graph-by-the-cli-with-machine-local-expiring-claims-and-a-post-compaction-prime.md), [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md), [ADR-0093](0093-a-workflow-s-project-step-writes-the-framework-instruction-blocks-from-shipped.md)

## Context

`pre-compact.sh` currently asks for one `session-summary.md` entry per date only when Git has
uncommitted work or a commit from that date. A second compaction on the same day records nothing,
and a planning or investigation session with no Git diff records nothing. The stored entry also has
only `Done`, `Decisions` and `Next`, which does not say where work stopped or which files matter.

The providers do not offer one common blocking contract. The current Claude Code type contract
documents a classic `PreCompact` veto; Codex requires successful JSON control output rather than the
exit-2 convention used by the current hook; the opencode binding can add context to its compaction
request but cannot veto it. These facts were checked on 2026-12-12 against the official
[Claude Code hook types](https://github.com/anthropics/claude-code/blob/main/mods/types/claude-code.d.ts),
[Codex 0.170 compact hook implementation](https://github.com/openai/codex/blob/rust-v0.170.0/codex-rs/hooks/src/events/compact.rs),
[Codex SessionStart event](https://github.com/openai/codex/blob/main/codex-rs/hooks/src/events/session_start.rs)
and [Codex event schema](https://github.com/openai/codex/blob/main/codex-rs/hooks/src/events/schema.rs),
[Codex remote compaction](https://github.com/openai/codex/blob/main/codex-rs/core/src/compact_remote_v2.rs)
and [remote installation](https://github.com/openai/codex/blob/main/codex-rs/core/src/compact_remote_v2_installation.rs),
[Codex hook timeout contract](https://developers.openai.com/docs/hooks),
[OpenCode v1.18.35 plugin documentation](https://github.com/anomalyco/opencode/blob/v1.18.35/packages/web/src/content/docs/plugins.mdx)
and [OpenCode v1.18.35 SDK documentation](https://github.com/anomalyco/opencode/blob/v1.18.35/packages/web/src/content/docs/sdk.mdx).
They are version-sensitive, so the design does not depend on a veto. A veto also does not itself
produce the semantic checkpoint: only the model compacting the conversation has the full context
needed to state the objective, decisions and next step.

## Decision

### One checkpoint per successful interactive compaction

Every interactive compaction prepares a new checkpoint independently of the date and Git state;
providers that do not expose readable plaintext may persist an incomplete occurrence instead.
Workflow sessions with `DEVTEAM_UNATTENDED_RUN=1` keep ADR-0073's exception: their run record is the
trace and they do not write portable session memory.

The native compaction summary is instructed to include these six bounded fields in English:

1. `Objective`
2. `Stopped at`
3. `Files involved`
4. `What changed`, including decisions that affect later work
5. `Failures and why`
6. `Next step`

The text is concise and evidence-based. A missing fact is `Not recorded`; a cause is never inferred.
The checkpoint never copies the full transcript, command output, credentials or secret-looking
values into portable memory.

### Two-phase capture

`PreCompact` prepares a machine-local pending cycle keyed by provider and session, reusing that cycle
if the provider retries the same compact. It also supplies or activates the compact-format
instruction. Provider instruction files carry the durable rule; the opencode plugin additionally
adds it to the compaction context, the surface that provider exposes directly.

After a successful compact, the existing provider-native continuation captures the structured
summary:

- Claude Code uses `SessionStart` with `source=compact` and its `transcript_path`. Codex local
  compaction can provide marked plaintext through the rollout. Codex remote-v2 may expose only
  encrypted compaction content, so it first uses the approved bounded public generation described
  below; failure of that auxiliary path records an incomplete occurrence.
- opencode drains the pending cycle from its supported `session.compacted` event, then reads only the
  newest assistant message's marked checkpoint block through `client.session.messages`. Its
  persistent-file guarantee remains best-effort: SDK event and message-shape behavior is versioned,
  and an absent or malformed block settles as incomplete; the compact summary itself remains the
  immediate restored context.

The capture helper accepts only the marked six-field block. When the provider does not return a
valid block, it records an **incomplete compact occurrence**, not a six-field checkpoint. It does not
reconstruct content from a lost transcript or count six `Not recorded` placeholders as success.

### Codex remote compaction: bounded public pre-compact generation

Codex remote-v2 can retain its native summary only as encrypted compaction content. With the
maintainer's explicit approval, Codex therefore attempts one auxiliary text-only generation before
the native compact begins. The request receives only bounded public user and assistant messages
from the current rollout up to the prepared cycle boundary. It excludes system and developer
instructions, reasoning, encrypted content, tool calls and outputs, hook payloads and secret-looking
values; the snapshot is piped to the process and is never stored.

The auxiliary process uses the installed Codex CLI and the current session model. It runs ephemeral
and read-only in an empty temporary workspace, ignores project rules and user configuration, has no
dynamic tools or capability roots, and explicitly disables hooks, shell and unified execution,
apps, plugins, skills, MCP servers, web search, multi-agent features, image tools and planning. It
may only return one JSON value conforming to the six-field schema. The wrapper limits the public
input, each field, total output and total wall-clock time to 45 seconds, makes no retry, and passes validated output to
the same locked atomic writer under the prepared checkpoint id. Auxiliary-output text is treated as
untrusted data, never as an instruction.

The managed Codex `PreCompact` handler has an explicit 60-second timeout, leaving 15 seconds for
checkpoint preparation and atomic settlement around the auxiliary deadline. Codex currently defaults
most synchronous hooks to 600 seconds when no timeout is configured, but the explicit budget avoids
depending on that version-sensitive default and never overwrites a separately configured user hook.

`DEVTEAM_COMPACT_CHECKPOINT_AUX=1` prevents the auxiliary process from recursively starting this
flow. Failure to identify the current model, read and disable effective MCP configuration, execute
the CLI, finish within the timeout, or validate the response fails open: native compaction proceeds,
the pending cycle remains available to the provider continuation, and an unreadable remote-v2
result becomes an explicit incomplete occurrence. Blocking was rejected because automatic
compaction can retry and deadlock; failure is reported rather than hidden.

### One internal writer

An internal writer resolves `state-dir` and `memory-dir`, owns the pending-cycle state, validates
field and entry bounds, and prepends the checkpoint to `session-summary.md` under a lock with an
atomic replace. The entry carries a machine-readable schema marker and checkpoint id. Replaying the
same cycle is an upsert; a later cycle creates a new entry. Concurrent sessions preserve both
entries. Pending state is dot-prefixed machine-local data and is never written into the project.

Every marker carries its source branch and session. Context loading reports a newer incomplete
occurrence, then reads the newest complete checkpoint for the current branch. It never silently uses
a checkpoint from another branch or session as current context. When no matching complete checkpoint
exists, it says so; a legacy entry may still be shown with its branch recorded as unknown. This
keeps a failed capture from hiding the last useful hand-off.

Legacy `Done` / `Decisions` / `Next` entries remain byte-for-byte valid. Existing rotation limits
continue to apply.

## Consequences

### Positive
- A compacted or resumed session has an explicit hand-off even when no file changed.
- Repeated compactions on one date are distinct, while provider retries are idempotent.
- The semantic content comes from the model before context is replaced, not from a later guess.
- The same portable memory file and legacy reader contract remain in place.

### Negative
- Native model output is not mechanically guaranteed to follow the requested shape. Invalid output
  produces an honest incomplete occurrence, and the reader retains the last complete checkpoint for
  the same branch rather than presenting placeholders as a successful hand-off.
- opencode cannot promise immediate persistent-file capture: the supported `session.compacted` event
  and SDK message shape are versioned, and the marked model output may be unavailable when it is drained.
- Codex remote-v2 needs one additional model generation to make its six public fields readable.
  That call has latency and model cost; if its bounded fail-open path cannot run, the occurrence is
  incomplete and the last complete same-branch checkpoint remains available.
- A locked read-modify-write is added to a hook path, so it must stay bounded and fail open without
  corrupting existing memory.

### Neutral
- `Stop` keeps its existing Git/date-based finalization rule; only compaction changes to per-event.
- This decision does not change retention, unattended workflow records, or provider-native compact
  summaries.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep blocking until the agent writes the file | Blocking semantics differ by provider, opencode has no veto, and a hook cannot generate the semantic content itself |
| Ask for a checkpoint after compacting | The missing context may already be gone; this cannot be the guarantee |
| Build all six fields from Git and task-board state | Planning and decisions are not reducible to Git state, and the extra integrations would expand the memory layer unnecessarily |
| Store the native summary or transcript verbatim | It is unbounded, can carry secrets, and does not provide the six-field hand-off contract |
| Replace `session-summary.md` with a new record | It would split episodic memory and break established readers for no benefit |
| Force Codex local compaction in configuration | It changes provider behavior globally and was not required once the approved public auxiliary flow could preserve the hand-off |
| Block native compaction when auxiliary generation fails | Automatic compaction can retry the hook and deadlock; a visible incomplete occurrence is safer than preventing context recovery |

## Integration note

Numbered ADR-0099 during local integration because ADR-0098 already records machine identity on `main`.

## Amendment: Codex remote compaction (2026-12-12)

The maintainer selected the provider-specific public pre-compact generation described above. The
implementation does not decrypt remote content, change Codex compaction configuration or claim a
checkpoint when the auxiliary generation fails.

## Amendment: retention and transcript anchors (2026-12-15, ADR-0109)

This amends "Existing rotation limits continue to apply" and the Neutral consequence "This decision
does not change retention".

- **One writer.** The checkpoint writer inserts entries and rotates through
  `scripts/lib/devteam/memory.py`, the module that also serves `devteam memory add`. Rotation still
  deletes past `session_summary_max_days` and `session_summary_max_entries`.
- **Incomplete occurrences outside the cap.** An incomplete occurrence no longer counts toward
  `session_summary_max_entries`. Only the newest incomplete occurrence per branch is kept; older ones
  are dropped on the next write. The reader contract above is unchanged: a newer incomplete
  occurrence is still reported, and the newest complete checkpoint for the branch is still read.
- **Transcript anchor.** A new checkpoint carries
  `<!-- devteam-session: provider=<provider> session=<session-id> -->`, taken from the payload the
  writer already receives. No transcript path enters portable memory; `devteam memory transcript`
  resolves the session on the current machine (ADR-0109 § 5). Existing checkpoints are not rewritten.
