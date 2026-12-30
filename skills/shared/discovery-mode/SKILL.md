---
name: discovery-mode
description: Discovery before implementation — HARD-GATE, YAGNI, incremental.
disable-model-invocation: true
---

# Discovery Mode Patterns

## HARD-GATE

<HARD-GATE>
Do NOT produce any backlog, architecture document, implementation plan, or take any implementation action until you have presented the design or scope and the user has explicitly approved it.

The one exception: a change that meets every condition of `.dev-team-agents/skills/shared/plan-mode/SKILL.md` § Plan Size for a small change needs only its compact plan, and that plan is what the user approves.
</HARD-GATE>

Size the discovery to the request. Anything but that small change, or any doubt, passes this gate, with a document as short as the subject allows.

---

## Asking Questions

Follow `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` § Question Rounds.

---

## Scope Decomposition Check

Before asking detailed questions, assess the overall scope:

- If the request describes multiple independent subsystems (e.g., "build a platform with chat, billing, file storage, and analytics"), **flag this immediately**
- Do not spend questions refining details of a project that needs decomposition first
- Help the user split into sub-projects: what are the independent pieces, how do they relate, what order to build them?
- Then run the full discovery flow for the **first** sub-project only — each sub-project gets its own spec, plan, and implementation cycle

---

## Propose 2-3 Approaches

Before committing to a direction, present alternatives:

1. Identify 2-3 meaningfully different approaches with their trade-offs
2. **Lead with your recommendation** and explain why
3. Present conversationally — not as an equal-weight menu
4. The user can redirect; don't wait for them to ask for alternatives

Applies to: scoping strategies, architectural patterns, technology choices, and any decision with multiple valid paths.

---

## Incremental Validation

When presenting a design, spec, or architecture:

- Present **one section at a time**
- Ask "Does this look right so far?" before moving to the next section
- Straightforward sections can be 2-3 sentences; complex sections up to 200-300 words
- Revise a section when feedback comes before advancing to the next

---

## YAGNI

Remove unnecessary features from all designs ruthlessly:

- Only include what was explicitly requested or is clearly necessary
- If a feature sounds useful but wasn't asked for, flag it and let the user decide — do not include it silently
- Do not design for hypothetical future requirements

---

## Spec Self-Review

After writing any spec, overview, or architecture document, do a **silent inline review** before presenting it to the user. Fix issues directly — no need to narrate the review process.

| Category | What to Look For |
|----------|------------------|
| Placeholders | Any "TBD", "TODO", incomplete sections, vague requirements |
| Consistency | Internal contradictions, conflicting requirements between sections |
| Clarity | Requirements ambiguous enough to cause wrong implementation |
| Scope | Focused enough for a single plan — not covering multiple independent subsystems |
| YAGNI | Unrequested features, over-engineering, future-proofing that wasn't asked for |

Only flag issues that would cause real problems during implementation planning. Minor wording and style preferences are not issues.

---

## Assumptions

After the last question round, write the best spec you can and mark every open point that is not blocking:

> **Assumption [A1]:** [what was assumed]. Flagged for user confirmation.

---

## Discovery Lockfile

When multiple agents may run discovery concurrently (e.g., in a parallel spawn), use a lockfile to prevent duplicate discovery sessions from racing:

Run the block below **verbatim and in this order**. The staleness sweep must come *before* the bail-out, otherwise a lock left behind by a crashed agent blocks discovery forever.

```bash
LOCK=".claude/.discovery-lock"
mkdir -p "$(dirname "$LOCK")"

# 1. Sweep a stale lock first — a previous owner may have died before its EXIT trap ran.
#    `find -mmin` behaves identically on GNU and BSD/macOS; no date/stat parsing needed.
if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +30 2>/dev/null)" ]; then
    echo "Removing stale discovery lock ($(cat "$LOCK"))"
    rm -f "$LOCK"
fi

# 2. Bail out only if a lock is still held after the sweep — it is live.
if [ -f "$LOCK" ]; then
    echo "Discovery already in progress ($(cat "$LOCK")). Waiting for it to complete."
    exit 0
fi

# 3. Acquire.
echo "$AGENT_NAME $(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$LOCK"
trap 'rm -f "$LOCK"' EXIT
```

**Rules:**
- Write `<agent-name> <ISO-timestamp>` to the lock so the owner is identifiable. The timestamp is for humans reading the lock — staleness is judged from the file's own mtime, never by parsing that string.
- Never compute the age with `date -d "$(awk ...)"`: `date -d` is GNU-only, so on macOS it fails, and a `|| echo 0` fallback makes every lock look infinitely old and deletes locks that are still live.
- Remove the lock on EXIT (success or failure) via `trap`.
- 30 minutes is the staleness threshold; change it by editing the `-mmin +30` value.
- No scheduled job sweeps orphaned locks. A lock whose owner crashed persists until the next agent runs step 1 above — which is exactly why step 1 must not be skipped or reordered.
- Discovery sessions started by the user directly (not by parallel spawns) do not need the lockfile.

---

## User Review Gate

After the spec self-review passes, **always** ask the user to review the written document before proceeding:

> "Document written to `<path>`. Please review it and let me know if you want any changes before we move on."

Wait for explicit approval. If changes are requested, apply them and re-run the self-review. Only proceed once the user approves.

---

Parts adapted from obra/superpowers, `skills/brainstorming` (MIT, see `LICENSE`).
