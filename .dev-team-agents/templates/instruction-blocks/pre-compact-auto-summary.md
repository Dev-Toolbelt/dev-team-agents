<!-- dev-team-agents: pre-compact-auto-summary -->
# Pre-compact Session Checkpoint
Whenever this session is compacted, include one concise, marked checkpoint in the native compact
summary before context is discarded. Write it in English using exactly these headings:

```markdown
<!-- devteam-session-checkpoint -->
Objective: ...
Stopped at: ...
Files involved: ...
What changed: ...
Failures and why: ...
Next step: ...
<!-- /devteam-session-checkpoint -->
```

Use only facts from the current conversation. Put decisions that affect later work under `What
changed`. Write `Not recorded` for a fact that is unavailable; never infer a failure cause, copy a
full transcript or command output, or include credentials, tokens or secret-looking values. This
checkpoint is compact context, not a request to write project files during compaction.
