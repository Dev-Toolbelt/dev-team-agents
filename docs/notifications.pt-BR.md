# Notificações

Catálogo de todas as notificações que o Dev Team Agents dispara: código, nível, mensagem, o evento que dispara cada uma e com que frequência ela pode se repetir.

---

## Índice

- [Como uma Notificação Chega ao Usuário](#como-uma-notificação-chega-ao-usuário)
- [Título e Mensagem](#título-e-mensagem)
- [Ações de Clique](#ações-de-clique)
- [Início da Sessão](#início-da-sessão)
- [Fim de Turno](#fim-de-turno)
- [Esperando por Você](#esperando-por-você)
- [Task Board](#task-board)
- [Autopilot](#autopilot)
- [Banner de Resumo do Backlog](#banner-de-resumo-do-backlog)
- [Limites](#limites)
- [Silenciamento](#silenciamento)
- [Documentos Relacionados](#documentos-relacionados)

---

## Como uma Notificação Chega ao Usuário

```text
hook ──devteam_notify──▶ <state-dir>/notifications.jsonl ──devteam notifications watch──▶ app desktop ──▶ notificação nativa + sino
```

Quem dispara notificações são os hooks, nunca os agents. `scripts/hooks/lib/notify.sh` é o único que grava na fila. O app desktop acompanha a fila, mostra cada registro como notificação nativa do sistema operacional e guarda tudo no sino. Os mesmos hooks e a mesma fila valem para Claude Code, Codex e opencode (ADR-0017).

No Windows, o aviso usa o som de sistema `Notification.IM`; no macOS, usa `Ping`. O Linux mantém
o som padrão do desktop. Volume e foco do sistema operacional continuam mandando. **Pause** silencia
banner e som; um resumo de backlog toca uma vez, e avisos `critical` no Windows continuam lembretes
que podem ser dispensados.

---

## Título e Mensagem

O registro não traz título: o app escolhe pelo `code` (ADR-0078, `app/src/shared/notificationActions.ts`).

| Notificação | Título do banner |
|---|---|
| De um projeto (todos os códigos exceto `update.*`) | `<Nome do projeto> \| Dev Team Agents` |
| Da instalação: `update.available`, `update.applied` | `Dev Team Agents` |
| Resumo do backlog | `Dev Team Agents` |

O que diferencia uma notificação de outra é:

| Campo | Significado |
|---|---|
| `code` | Identificador estável que os clientes usam para distinguir notificações. A mensagem pode mudar; o código não |
| `level` | `info`, `warning` ou `critical`. Um banner `critical` fica na tela até ser fechado, onde o sistema operacional permite |
| `message` | Montada pelo hook no `language` do usuário (`en`, `pt-BR`, `es`; os demais caem para inglês) |

As mensagens abaixo são as versões em pt-BR. `<…>` marca um valor preenchido na hora.

---

## Ações de Clique

O app decide pelo `code`, do mesmo jeito no banner nativo e no sino.

| Código | O clique… |
|---|---|
| `update.available` | Abre o app com a faixa de atualização: "Version `<nova>` available" e o botão **Update now**, que roda `devteam update` com loading. Nada é instalado antes de apertar o botão |
| `health_check.never` | Abre a página do projeto e inicia o health check (`devteam doctor <path>`) com loading. A página também tem o botão **Health check** para rodar de novo |
| `update.applied` | Abre o app |
| Qualquer outro código | Abre o projeto da notificação |

`devteam doctor <path>` grava `last_health_check` no `state.json` do projeto, então `health_check.never` para de aparecer depois de um health check feito pelo app. Os textos da faixa e do botão são do próprio app e estão em inglês.

O app consulta a release mais nova no GitHub (`devteam update --check`) uma vez quando a tela principal abre e de novo depois de um clique em `update.available`, para a faixa aparecer enquanto houver atualização pendente. Sem o app, `devteam notifications list` mostra as mesmas mensagens; aí "Clique aqui" não leva a lugar nenhum, e `devteam update` ou `/devteam:health-check` fazem o mesmo trabalho.

---

## Início da Sessão

Disparadas por `scripts/hooks/session-start.sh` quando uma sessão abre.

| Código | Nível | Mensagem | Evento que dispara | Repetição |
|---|---|---|---|---|
| `update.available` | info | "Versão `<nova>` disponível! Clique aqui para atualizar." | Passou o intervalo de checagem (`update_check_interval_hours`) e o GitHub tem uma release mais nova. Num projeto vinculado dispara sempre, porque a atualização automática nunca roda ali (ADR-0071). Numa instalação v2, só quando `auto_update` está desligado ou a atualização automática falhou | 1x por versão nova |
| `update.applied` | info | "App atualizado para `<nova>`!" | A atualização automática foi aplicada com sucesso. Isso só acontece numa instalação v2, cuja fila o app não lê, então hoje o app nunca a mostra | 1x por versão nova |
| `docs.session_summary_stale` | warning | "Faz `<N>` dias desde a última entrada no Session Summary, atualize-o quando puder." | A entrada mais recente do `session-summary.md` é mais antiga que `docs_stale_after_days` | 1x por dia |
| `health_check.never` | warning | "Nunca foi executado o health check no projeto! Clique aqui para executar." | Nunca houve health check (nem `/devteam:health-check` nem `devteam doctor <path>`) e o projeto já está em uso (existe `docs/project.md` ou session summary) | 1x por dia |
| `layout.upgrade_available` | info | "Este projeto ainda guarda sua memória em .dev-team-agents/user-data — execute `devteam upgrade` para movê-la para o store. Nada é movido até você fazer isso." | Projeto vinculado que ainda guarda a memória dentro do próprio projeto | 1x por dia |

Links que viraram arquivos comuns não geram notificação: o agent recebe o marcador `[DEVTEAM:SYMLINK_BROKEN]` no início da sessão e avisa o usuário dentro dela.

---

## Fim de Turno

Disparadas por `scripts/hooks/stop/04-notifier.sh` ao fim de cada turno.

| Código | Nível | Mensagem | Evento que dispara | Repetição |
|---|---|---|---|---|
| `context.warning` | warning | "`<sessão>` está com a janela de contexto se aproximando do limite (≈`<N>`%). Considere /compact ou uma nova sessão." | O uso de contexto, medido pelo transcript, chega a `context_window_percent_warning` | 1x por sessão, expira em 2h |
| `context.critical` | critical | "`<sessão>` está com a janela de contexto em ≈`<N>`%. Execute /compact agora ou inicie uma nova sessão para manter a qualidade das respostas." | O uso de contexto chega a `context_window_percent_limit` | 1x por sessão, expira em 2h |
| `session.uncommitted` | info | "Você executou `<N>` ações e ainda não commitou elas, considere fazer um commit." | As três condições juntas: turnos ≥ `session_no_commit_turns`, `HEAD` igual ao do início da sessão e working tree com alterações | 1x por sessão |
| `tip.daily` | info | "Dica: `<dica do dia>`" | Primeiro Stop do dia. As dicas se alternam pelo dia do mês, a partir de `scripts/hooks/stop/tips/tips.<lang>.txt` (15 por idioma) | 1x por dia |

O uso de contexto é medido contra a janela do modelo em execução: `model_max_tokens` quando positivo; senão, o que o provider informa; senão, `scripts/lib/model-context.json` (ADR-0074). Quando o transcript não pode ser lido, entra uma heurística por número de turnos (100% ≈ 45 turnos). `<sessão>` nomeia a sessão como em [Esperando por Você](#esperando-por-você); sem id de sessão, a mensagem começa em "Janela de contexto".

---

## Esperando por Você

Disparada por `scripts/hooks/session-waiting.sh` quando uma sessão para esperando o usuário (ADR-0080). `<sessão>` é o título da sessão cortado em 15 caracteres e entre aspas, ou os 8 primeiros caracteres do id, como nas notificações do task board.

| Código | Nível | Mensagem | Evento que dispara | Repetição |
|---|---|---|---|---|
| `session.waiting` | info | Pergunta: "`<sessão>`: `<pergunta>`", com "(+`<N>`)" quando há mais perguntas. Aprovação: "`<sessão>` está esperando sua aprovação para rodar `<ferramenta>`: `<comando>`" (o Claude Code não informa o comando) | Uma ferramenta de pergunta roda (Claude Code `AskUserQuestion`, Codex `request_user_input`, opencode `question`), ou um pedido de aprovação abre (Claude Code `permission_prompt` após ~6 s, Codex `PermissionRequest`, opencode `permission.asked`). Nunca numa execução de workflow sem ninguém | 1x por pedido, expira em 1h |

A pergunta e o comando são cortados em 100 caracteres. O Claude Code também mostra o próprio aviso para o mesmo pedido; desative-o nas configurações do Claude para receber um banner só.

---

## Task Board

Disparadas por meio de `scripts/hooks/lib/task-board.sh`. Estas mensagens identificam a sessão pelo título que o provider dá a ela, entre aspas e cortado em 15 caracteres. Sem título, usam os 8 primeiros caracteres do id.

| Código | Nível | Mensagem | Evento que dispara | Disparada por | Repetição |
|---|---|---|---|---|---|
| `tasks.session_done` | info | "Sessão "`<título>`": todas as tarefas foram concluídas." | A última tarefa aberta da sessão foi concluída, ou uma revisão liberou a última tarefa que estava em review | `post-tool-use/01-task-board.sh`, `pre-tool-use/04-task-board.sh`, `stop/00b-task-board.sh` | 1x por sessão |
| `tasks.review_findings` | warning | "Sessão "`<título>`": a revisão encontrou `<N>` problema(s); as tarefas continuam em revisão." | Uma janela de revisão terminou com `findings > 0` no marcador `review-result` | `post-tool-use/01-task-board.sh` (resultado de agent), `stop/00b-task-board.sh` (revisão por comando ou prompt) | 1x por janela de revisão |
| `tasks.pr_created` | info | "Sessão "`<título>`": PR #`<número>` criado." (GitLab: "MR !`<número>`") | Um PR ou MR foi criado com sucesso | `stop/00b-task-board.sh` | 1x por PR/MR |
| `tasks.session_abandoned` | warning | "A sessão "`<título>`" terminou com `<N>` tarefa(s) em aberto." | A sessão terminou com tarefas ainda abertas. Só no Claude Code e no Codex, porque o opencode não tem evento de fim de sessão | `session-end.sh` | 1x por sessão |

---

## Autopilot

Disparada quando uma execução do autopilot termina (ADR-0089). Um clique abre o projeto.

| Código | Nível | Mensagem | Evento que dispara | Disparada por | Repetição |
|---|---|---|---|---|---|
| `autopilot.finished` | info quando a execução terminou `done`, senão warning | "Execução do autopilot concluída (`<reason>`): `<done>`/`<total>` etapas concluídas, `<decisions>` decisão(ões) para revisar." | Uma execução do autopilot termina | `devteam autopilot end`, ou o `stop-check` do hook Stop | 1x por execução (chave de deduplicação `autopilot.finished:<run_id>`), expira em 72h. `suppress_notifications` se aplica |

---

## Banner de Resumo do Backlog

Quando o app encontra **mais de três** notificações na fila (o que se acumulou enquanto ele estava fechado), mostra um único banner de resumo no lugar de um por registro. Todos os registros continuam indo para o sino.

| Parte | Conteúdo |
|---|---|
| Título | "Dev Team Agents" |
| Corpo | "`<N>` notifications from `<projetos>`. They are all in the bell." Se houver um registro `critical` entre eles, a mensagem dele abre o corpo e o banner fica na tela |

Esse texto é gerado pelo próprio app e está fixo em inglês.

---

## Limites

Os valores padrão vêm de `scripts/lib/preferences-defaults.json`.

| Preferência | Padrão | Usada por |
|---|---|---|
| `context_window_percent_warning` | `55` | `context.warning` |
| `context_window_percent_limit` | `65` | `context.critical` |
| `model_max_tokens` | `0` (automático) | `context.*` — um número positivo fixa o tamanho da janela |
| `session_no_commit_turns` | `8` | `session.uncommitted` |
| `docs_stale_after_days` | `30` | `docs.session_summary_stale` |
| `update_check_interval_hours` | `24` | `update.*` |

---

## Silenciamento

`suppress_notifications` é aplicado por `notify.sh` antes de qualquer registro entrar na fila:

| Valor | Comportamento |
|---|---|
| `false` (padrão) | Enfileira todas |
| `true` | Não enfileira nenhuma |
| `["info"]` | Pula só os níveis listados |

`update.available` ignora a lista de níveis e só é silenciada por `true`: com `auto_update` desligado, é a única forma de o usuário saber que saiu uma correção.

O **Pause** do app silencia os banners apenas naquela sessão do app; as notificações pausadas continuam indo para o sino.

---

## Documentos Relacionados

- [`CLAUDE-md/notifications.md`](../CLAUDE-md/notifications.md) — formato do registro, fila, canais e estimativa de contexto (referência para contribuidores)
- [`skills/shared/notifier/SKILL.md`](../skills/shared/notifier/SKILL.md) — tabela canônica de códigos e como um hook dispara uma notificação nova
- [Preferências do Usuário](user-preferences.pt-BR.md) — todas as chaves de preferência, incluindo os limites acima
- [ADR-0017](development/adrs/0017-notifications-are-delivered-by-the-desktop-app-through-a-machine-local-queue.md) — por que as notificações passam pelo app desktop
- [ADR-0078](development/adrs/0078-notification-titles-and-click-actions-are-chosen-by-the-desktop-app-from-the-notification-code.md) — títulos dos banners e ações de clique
- [ADR-0074](development/adrs/0074-the-context-window-notifier-measures-against-the-running-model-s-window.md) — como a janela de contexto é medida
