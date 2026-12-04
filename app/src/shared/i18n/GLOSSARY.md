# Translation glossary

Reference for every Brazilian Portuguese text in the catalog. Keep it next to the translations and update it when a term is decided.

## Tone and form of address

- Address the user as "você", never "tu" or the formal "o senhor / a senhora".
- Friendly and direct, the same voice as the English text. Short sentences, active verbs.
- Buttons use the infinitive or a noun ("Salvar", "Cancelar"); messages to the user use "você" ("Você saiu da conta.").
- Keep punctuation and placeholders (`{name}`, `{count}`) exactly as in English.

## Terms kept in English

Same list as the Terminology section of `docs/backlog/overview-app-i18n.md`. These stay in English in every Portuguese text, because Brazilian developers use them as-is:

- sprint
- backlog
- branch
- commit
- merge
- pull request
- worktree
- deploy
- plugin
- hook
- skill
- prompt
- build (a packaged version of the app; developers say "build" in Portuguese, so "build de desenvolvimento", "build sem assinatura")

The word for the product itself is "app", never "aplicativo" ("O app está atualizado").

"push" and "stash" are not on that list, so they are translated like any other verb until the overview adds them.

## Product names never translated

The lint skips a text that is exactly one of these names. The list lives in `productNames.json` next to this file and must match this section.

- dev-team-agents
- devteam
- Claude Code
- OpenAI Codex
- opencode
- Docker
- Git
- GitHub
- GitLab
- Jira
- Linear

## Not translated at all

Agent output, user-written content, file contents, messages returned by the command-line tool, and technical identifiers (commands, paths, branch names, preference keys, agent and skill IDs) are shown exactly as received.
