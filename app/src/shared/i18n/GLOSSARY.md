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
- bind (the "devteam bind" step and "Tipo de bind": it is the command's own name, so the text matches what the user types)
- build (a packaged version of the app; developers say "build" in Portuguese, so "build de desenvolvimento", "build sem assinatura")

The word for the product itself is "app", never "aplicativo" ("O app está atualizado").

"push" and "stash" are not on that list, so they are translated like any other verb until the overview adds them.

## Also kept in English

- store, harness, upgrade: the command and component names the CLI uses ("devteam upgrade", the global store, the harness version), so the text matches what the user sees in a terminal.
- Worktree is a column and a tab name, kept as in the glossary list above.

## Terms decided in Portuguese

- workflow = "fluxo de trabalho": not on the kept-English list, and the plain Portuguese phrase reads clearly to non-developers.
- canvas = "grafo": the Canvas view draws the agent task graph, and a Portuguese word that names what it shows avoids a loanword that reads as "canvas" the fabric. Task board = "quadro de tarefas", Board = "Quadro".
- working tree = "diretório de trabalho": "worktree" stays English, so the git concept it is easy to confuse with gets a plain Portuguese phrase instead of "árvore de trabalho".
- Git states "staged", "detached", "upstream", "fetch", "HEAD", "rebase" and the Docker words "stack", "compose", "container", "volume" stay English: they are the names the tools print, so the text matches the terminal. "Up" and "Down" on a stack read "Subir" and "Derrubar"; "Stop" reads "Parar".
- step = "etapa": one word for every numbered stage ("Etapa 2 de 6"), so wizard steps and workflow steps read the same.
- push (verb or noun in a Preferences text) = "envio" / "enviar": "push" is not on the kept-English list, so it is translated; the command name `/devteam:push` stays as typed.
- dirty tree = "diretório de trabalho com alterações": follows the working tree decision above.
- Preference keys, stored values and the language, browser and product names in the choice lists (English, Português (Brasil), Español, Google Chrome, Chromium, Firefox, Safari, Microsoft Edge, GitHub Actions) are shown as written.

- secret = "segredo", credentials = "credenciais", keychain = "chaveiro do sistema operacional", secret store = "cofre de segredos": plain Portuguese for what the person sees on the Credentials and Integrations screens. "token" stays as written, as in the rest of the app.
- Reference to a password manager ("op://", "bw://") = "referência do gerenciador de senhas": the scheme text itself stays as typed.
- Navigation: sidebar = "barra lateral", tab = "aba", section = "seção", "All projects" = "Todos os projetos", "switch project" = "trocar de projeto", Metrics = "Métricas", Library = "Biblioteca", Preferences = "Preferências", Extensions = "Extensões", health check = "verificação de saúde", pin = "fixar", unbind = "desfazer bind". A bound project "tem bind". Git, Docker and Plugins read the same in both languages.
- Plugin names, manifest labels and install hints, integration and provider names, and credential names are shown as received, never translated.
- Catalog and Global Skills: provider = "provedor", tier = "nível", quarantine = "quarentena" (of the store), symlink = "link simbólico" ("atalho" on the short badge), "the bound version" = "a versão do bind" (bind stays English). The agent, skill and command names, descriptions, categories, tiers, models, roots, paths and CLI errors shown beside them are as received.
- App shell: Projects = "Projetos", Integrations = "Integrações", Board tab = "Quadro", withheld = "bloqueado" (the word the write buttons show for an action the app refuses to run), "exit {code}" keeps the English word because the exit code is the CLI's. CLI errors, hints, notices, withheld reasons from the CLI, versions and the CLI's list of searched places are shown as received.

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
