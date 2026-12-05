<!-- dev-team-agents: pre-compact-auto-summary -->
# Pre-compact Hook — Auto Session Summary
When `/compact` is blocked by the `pre-compact.sh` hook with the message "SESSION SUMMARY REQUIRED (pre-compact)", do the following **automatically, without asking the user**:

1. Read `.dev-team-agents/memory-dir` to find the session summary path (resolves to `.dev-team-agents/user-data/session-summary.md` on layout 1, `data/projects/<project_id>/session-summary.md` on layout 2). Write a new entry at the top using this format:
   ```
   ## YYYY-MM-DD HH:MM:SS | [brief task title]
   **Done**: what was implemented or changed

   **Decisions**: key choices made and why

   **Next**: what remains or is recommended next

   ---
   ```
   - Use today's date and current time
   - Base the content on the current conversation context
   - Always write in English
2. After writing, tell the user: "Session summary written. Run `/compact` again to proceed."

Do not ask for confirmation. Do not wait for user input. Write and notify immediately.
