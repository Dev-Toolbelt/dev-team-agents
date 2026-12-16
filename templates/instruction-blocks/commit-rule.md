<!-- dev-team-agents: commit-rule -->
## Commit Rule (dev-team-agents)
On every git commit, from `/devteam:commit` or a direct request:

1. Load the `conventional-commits` skill before writing the commit message
2. If `git log --oneline -10` shows the project's own pattern (e.g. `[feature]`, plain imperative, a Jira prefix), follow it instead of Conventional Commits
3. Never include AI attribution: no `Co-Authored-By: Claude`, no `🤖 Generated with Claude Code`, no AI tooling references in commit messages, PR titles or PR bodies
4. Show the skill's **Work Summary Table** before presenting the commit plan, whether the commit is planned or executed directly
