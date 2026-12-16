# ADR-0109: Episodic memory is written by the CLI, rotated mechanically, searched on demand and linked to transcripts

**Date:** 2026-12-15
**Status:** Accepted; amends ADR-0048 and ADR-0099
**Deciders:** project maintainer, software-architect
**Applies to:** `scripts/lib/devteam/memory.py`, `scripts/lib/devteam/cli.py`, `scripts/hooks/lib/session-summary-checkpoint.py`, `scripts/hooks/lib/memory-hook.py`, `scripts/hooks/session-start.sh`, `scripts/hooks/stop/01-session-summary.sh`, `skills/shared/project-context/references/session-summary-write-rules.md`
**Relates to:** [ADR-0013](0013-portable-and-machine-local-split-of-the-data-store.md) (portable and machine-local split), [ADR-0048](0048-a-context-hints-channel-and-deterministic-per-prompt-recall-from-the-retrieval-indexes.md) (hints channel and recall), [ADR-0050](0050-setup-mines-local-session-transcripts-and-pr-review-threads-into-proposed-rules.md) (per-provider transcript readers), [ADR-0099](0099-every-interactive-compaction-records-a-structured-session-checkpoint.md) (compact checkpoints)

## Context

The episodic layer is `<memory-dir>/session-summary.md`. Agents write it with their own file tools,
prompted by the `Stop` hook; the compact checkpoint writer (ADR-0099) is the only code that writes it
and the only place `rotate()` runs. The analysis in
[`plan-memory-retrieval-hardening.md`](../plan-memory-retrieval-hardening.md) measured this
repository's own store on 2026-12-15:

- The file was 57,374 bytes and 31 entries, over the 30-entry cap, because agent-written entries are
  never rotated mechanically. An edit-based write needs the file read first, about 14k tokens per
  session end.
- 4 of the 31 entries were empty `Compaction occurrence` stubs (status Incomplete) taking retention
  slots from real entries.
- The episodic layer has no search: anything past the newest entry is reachable only by reading the
  whole file. A hand-kept `session-summary.archive.md` (53 entries) exists that no code reads.
- The Promotion Guard looks for a whole decision sentence as an exact substring of ADR and wiki
  bodies and reads only the first 50 files, so it warns on nearly every expiring decision.

Two external projects were evaluated. `zilliztech/memsearch` keeps Markdown as the source of truth
with a derived Milvus index (dense embeddings plus BM25, fused with RRF), recalls on demand in three
layers (snippet, section, transcript) and injects a size-capped recent-memory preview at session
start. `ayghri/i-have-adhd` is an output-style skill whose relevant parts are re-injection after
compaction and a display cap that never limits what is retained.

## Decision

### 1. One writer for the session summary

`scripts/lib/devteam/memory.py` owns reading and writing `session-summary.md`. The CLI and the hooks
call it; `session-summary-checkpoint.py` delegates rotation and entry insertion to it. Every write
takes `.session-summary.lock` (through `memory.commit()`, D-006) and replaces the file atomically. The CLI does not take the store lock.

- `devteam memory add` reads JSON on stdin with `title` (required), `done`, `decisions`, `next` and
  an optional `agent`; flags are an equivalent alternative. Date and time are set by the CLI.
- An entry is inserted in date order. An `agent` contribution to an existing entry of the same day
  and title is appended under that agent's sub-heading, as the multi-agent write rule already says.
- The model still writes the content. No model call is made by the writer.
- Editing the file by hand remains valid and is the fallback when the CLI is unavailable. A block
  the module cannot parse is kept verbatim where it is.

### 2. Rotation runs on every write and still deletes

Retention keeps `session_summary_max_days` and `session_summary_max_entries` (no new preference
key). Rotation runs on the next write through the module (a CLI write or a compaction checkpoint), not
on every file save, and deletes whole dated blocks past the limits, as today. A hand edit runs no code,
so on the fallback path (CLI unavailable) the agent trims entries beyond the cap by hand.

- Incomplete compaction stubs do not count toward the entry cap. Only the newest stub per branch is
  kept; older ones are dropped on the next write. A stub carries no decision, so dropping it raises
  no Promotion Guard warning.
- The Promotion Guard scores an expiring `Decisions` or `What changed` line against the ADR and wiki
  index rows (Keywords and title stems, with `recall.py` stemming) instead of searching raw bodies.
  It still reports and never blocks or promotes.

### 3. The archive is read, never written

No code writes, rotates into or reformats `session-summary.archive.md`. When the file exists in the
memory directory, search and show read it read-only. `upgrade.py` `ENTRY_RECORDS` is unchanged.

### 4. Search is lexical and on demand

`devteam memory search <query>` ranks entries of the summary and the archive with BM25 over
`recall.py` stems (`--limit`, default 5) and returns snippet rows (L1): id, date, title, one line,
source file. `devteam memory show <id>` returns one full entry (L2); `show --latest [--branch]`
returns the newest complete entry for the current branch, or the newest complete entry with the
branch reported as unknown on a detached HEAD. `show --latest` only finds entries that carry a branch
(CLI-written entries and checkpoints). Hand-written and pre-existing entries are not surfaced by it; the
fallback for them is `devteam memory search <task keywords>`. `devteam memory status` reports entry count, size,
stub count and ordering problems, and `devteam doctor` carries the same block. Nothing from the
episodic layer is injected per prompt; the agent calls the search when it needs history.

### 5. Transcript links keep machine paths out of portable memory

A new entry and a new checkpoint carry one anchor comment:
`<!-- devteam-session: [provider=<provider> session=<session-id>] [branch=<token>] -->`, with the branch token added by D-011 (see Implementation notes). No path, host or user name is
stored. `devteam memory transcript <id> [--turns N]` (L3) finds the transcript on the current
machine at read time and returns at most N turns (default 6), each capped at 2,000 characters and
passed through `tasks.redact`. An anchor from another machine, or an unreadable transcript, is
reported as such.

| Provider | Session id | Where the transcript is found |
|---|---|---|
| claude | `session_id` in the Stop, SessionStart and PreCompact payloads | `~/.claude/projects/<slug>/<session-id>.jsonl`, worktrees under `<slug>--worktrees-…` |
| codex | `session_id` in the hook payloads | `${CODEX_HOME:-~/.codex}/sessions/**/rollout-*.jsonl`, matched by the `session_meta` line |
| opencode | `session_id` in the plugin's `session.idle` and `session.created` payloads | `opencode.db` (SQLite) under `${XDG_DATA_HOME:-~/.local/share}/opencode/`, read-only; the legacy JSON layout is best-effort |

The locations are the ones `mining.py` already reads (ADR-0050); the resolver reuses them, one
reader per provider in `ALL_PROVIDERS`. Entries written through `devteam memory add` are recorded as
pending in the dot-prefixed `.memory-pending-anchors.json` in the machine-local state dir, guarded by
`lock.Lock` (not the store lock), keyed by checkout path; the `Stop` hook stamps the anchor from its
payload on pending entries of its checkout. A pending item is stamped only when it falls within 6
hours; otherwise it expires unstamped. Inside that window, two sessions running concurrently in the same
checkout can still attribute an entry to whichever session's `Stop` fires first. This is a documented
limitation, not a case where no anchor is written. Entries written before this decision keep no anchor.

### 6. One cold-start pointer, through the hints channel

`session-start.sh` queues one `[DEVTEAM:HINT]` line with the newest complete entry for the current
branch, `Next` first, then the title, about 200 characters. It is queued on startup, resume and clear
sources, not after a compaction, whose summary already carries the hand-off. Delivery is the
ADR-0048 channel, so all three providers receive it with no new wiring.

### 7. Vector retrieval is not part of the core

No embedding model, vector store or new runtime dependency enters the core. memsearch as an optional
plugin that indexes this Markdown with its own capture turned off was evaluated and deferred: it
needs `pymilvus`, `milvus-lite`, a local embedding model of about 568M parameters and a watcher
process, it overlaps the Context Mode plugin, and its default `Stop` capture would create a second
episodic layer. Per-turn LLM summarization and LLM-maintained project or user files are rejected.

## Rationale

The file handling was the expensive and error-prone part of the episodic layer, and none of it needs
a model; the content does. Moving the first into one module removes the full-file read from every
session end and makes rotation happen where entries are written. Lexical search over a few hundred
entries needs no index and stays deterministic, which ADR-0048 already chose for per-prompt recall.
Storing a provider and session id instead of a transcript path keeps the summary portable (ADR-0013)
while still letting the machine that ran the session read the original turns.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| Keep agent-written entries and only document a trim step | That is the status quo the measurements describe: rotation does not happen and the read cost stays |
| Archive rotated entries instead of deleting them | Declined by the maintainer at plan approval; deletion with the Promotion Guard stays the retention model |
| Inject a recent-memory body at session start (memsearch's 1,800-byte preview) | The hints budget is 5 lines and about 1,200 characters; one pointer line plus on-demand `show` gives the same reach at a fraction of the cost |
| Store the transcript path in the entry | A machine path in portable memory exposes the user's home layout and is wrong on every other machine |
| A machine-local map from entry to transcript path | Not needed: each provider's location is derivable from the session id, as `mining.py` already does |
| memsearch hybrid search in core, or as a default plugin | Heavy runtime, a second episodic layer, and overlap with Context Mode; deferred as an opt-in plugin candidate |
| Per-turn summarization by a model at `Stop` | A model call per turn, network access and cost, duplicating the session summary |

## Consequences

**Positive**
- Writing an entry no longer reads the summary into the model context, and rotation happens on every write.
- Older decisions are reachable at snippet cost, including the hand-kept archive.
- A past session's exact turns are reachable on the machine that ran it, for all three providers.
- Empty stubs stop pushing real entries out of the cap.

**Negative**
- The CLI gains five subcommands whose `--json` output is public API (ADR-0011); a later shape change is breaking.
- Anchors depend on provider transcript formats that change; the readers must skip what they cannot parse.
- Stamping anchors after the fact can misattribute an entry when two sessions run concurrently in one checkout inside the 6-hour window; the first `Stop` to fire wins. Entries that expire unstamped keep no anchor.

**Risks**
- Transcript turns can carry secrets or untrusted text. Mitigation: redaction, turn and character caps, and data framing, the same treatment as recall and hint lines.
- A mis-parsed hand-edited file could lose content. Mitigation: unparsed blocks are kept verbatim, and rotation removes only whole dated blocks.

## Implementation notes (2026-12-15)

Recorded while the decision was still unmerged, so the text matches the shipped code. The anchor
carries a `branch=<token>` field (D-011): CLI-written entries record their branch, and `latest()`
matches on the branch from the checkpoint marker or the anchor, with no any-branch fallback. The
pending-anchor file is guarded by `lock.Lock` in the state dir, not the store lock, and the 6-hour
window is the ambiguity rule in § 5. The lock taken by `devteam memory` writes is only
`.session-summary.lock`, through `memory.commit()` (D-006). The recall cache is keyed as ADR-0048
describes (amended by D-007).

## Amendments to other ADRs

- **ADR-0048:** the shown-set is cleared at compaction, recall adds language-neutral signals and an
  overflow line naming the index grep to run (amendment items 1 to 3). Recorded in that ADR.
- **ADR-0099:** incomplete stubs are collapsed outside the entry cap, and checkpoints carry the
  transcript anchor. Recorded in that ADR.
