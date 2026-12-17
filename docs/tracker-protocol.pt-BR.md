# Protocolo de Tracker

Como o dev-team-agents planeja e acompanha o trabalho em uma ferramenta de backlog: um protocolo, com um adaptador para cada ferramenta. GitHub Issues é o primeiro adaptador.

Este guia percorre o fluxo. As regras em si ficam nas skills, e cada seção abaixo linka a que é dona dela.

---

## Índice

- [O que é o protocolo](#o-que-é-o-protocolo)
- [Ativar](#ativar)
- [Regras em resumo](#regras-em-resumo)
- [Fluxo por comando](#fluxo-por-comando)
- [Templates incluídos](#templates-incluídos)
- [Consentimento e segurança](#consentimento-e-segurança)
- [Adicionar outro tracker](#adicionar-outro-tracker)
- [Documentos relacionados](#documentos-relacionados)

---

## O que é o protocolo

O protocolo define o que deve acontecer quando um item do backlog muda. Um adaptador define como uma ferramenta faz isso. Comandos e agentes seguem o protocolo, então se comportam do mesmo jeito em qualquer ferramenta.

| Camada | Arquivo | Responde |
|---|---|---|
| Protocolo | [`skills/shared/tracker-protocol/SKILL.md`](../skills/shared/tracker-protocol/SKILL.md) | O quê: entidades, status, eventos, convenções, consentimento |
| Adaptador | `skills/integrations/<tracker>/SKILL.md` | Como: as chamadas e campos em uma ferramenta |
| Detalhe do adaptador | `skills/integrations/github-issues/references/` | Comandos `gh` exatos e formatos do GitHub |

**Por que existe.**

- Planos e sprints mantêm a mesma forma, qualquer que seja a ferramenta que os guarda.
- A pasta `docs/` guarda o raciocínio (escopo, épicos, specs, ADRs). O tracker guarda status, responsável e conversa. Uma tarefa linka para a sua spec. Ela nunca copia o conteúdo.
- Os arquivos de sprint locais continuam sendo a entrada do CLI `devteam backlog`. O CLI nunca chama um tracker ([ADR-0116](development/adrs/0116-backlog-trackers-implement-one-tool-agnostic-protocol-and-github-issues-is-its-first-adapter.md), [ADR-0044](development/adrs/0044-the-sprint-backlog-is-read-as-a-graph-by-the-cli-with-machine-local-expiring-claims-and-a-post-compaction-prime.md)).

Qual adaptador roda para cada valor de `BACKLOG_LOCATION` está em [§ Adapter Selection](../skills/shared/tracker-protocol/SKILL.md). Em resumo: `local` (ou sem a chave) usa os arquivos em `docs/backlog/` e não executa eventos, e `github-issues` usa o adaptador do GitHub.

---

## Ativar

### 1. Defina o local

Adicione uma linha ao bloco `## dev-team-agents` do seu `CLAUDE.md` (ou `AGENTS.md`):

```markdown
BACKLOG_LOCATION: github-issues
```

Os valores válidos estão listados em [`skills/shared/auto-routing/SKILL.md`](../skills/shared/auto-routing/SKILL.md). Nenhuma outra configuração seleciona o adaptador.

### 2. Provisione o repositório

Rode `/devteam:setup`. Para o GitHub, ele faz o seguinte e pergunta antes de cada escrita:

| Etapa | O que acontece |
|---|---|
| Repositório | Cria ou verifica o repositório (veja [`setup-scan`](../skills/shared/setup-scan/SKILL.md) § GitHub Repository Provisioning) |
| Labels | Cria as labels que faltam a partir de `labels.json`. As existentes são puladas e reportadas |
| Formulários de issue | Copia os formulários para `.github/ISSUE_TEMPLATE/`, só os arquivos que não existem |
| Template de PR | Copia o template de PR só quando o projeto não tem um |

O setup nunca cria nem registra um quadro de projeto. Se o repositório tem quadros vinculados, o `/devteam:plan` os encontra e pergunta uma vez por sessão se quer usar algum.

### 3. Verifique os pré-requisitos

| Verificação | Comando | Esperado |
|---|---|---|
| GitHub CLI instalado | `gh --version` | Uma linha de versão |
| Autenticado | `gh auth status` | Logado (o token nunca é impresso nem lido) |
| Repositório acessível | `gh repo view --json nameWithOwner,hasIssuesEnabled,viewerPermission` | `hasIssuesEnabled: true`, `viewerPermission` `WRITE` ou superior |

Com `viewerPermission` `READ`, os agentes leem o backlog e não oferecem escritas.

### 4. Planeje

Rode `/devteam:plan "<feature>"`. A primeira escrita remota vem depois que você aprova a tabela do lote (veja [Fluxo por comando](#fluxo-por-comando)).

---

## Regras em resumo

Um exemplo curto por regra. A seção da skill linkada ao lado de cada uma é a fonte da verdade.

**Status.** São seis: `todo`, `in_progress`, `in_review`, `blocked`, `done`, `cancelled`. No GitHub, uma tarefa fica `in_progress` quando existe um comentário Start e `done` quando a issue é fechada como concluída. Fonte: protocolo [§ Status Set](../skills/shared/tracker-protocol/SKILL.md), leituras do GitHub em [§ Status mapping](../skills/integrations/github-issues/SKILL.md).

**Reconciliação.** O Passo 2 do `/devteam:sprint` lê cada issue vinculada e corrige o arquivo de sprint local. Um sinal positivo do tracker vence, e a ausência de um sinal nunca faz uma tarefa voltar atrás. Por exemplo:

| Estado da issue | Resultado local |
|---|---|
| Fechada, `COMPLETED` | `[x] Done`, `Finished` a partir de `closedAt` |

Fonte: protocolo [§ Local Mirror](../skills/shared/tracker-protocol/SKILL.md), leituras do GitHub em [§ Reconciliation](../skills/integrations/github-issues/SKILL.md).

**Branches, commits e pull requests.** A branch é nomeada a partir do número da issue, em minúsculas e com hífens. Fora de uma sprint, `/devteam:backend`, `/frontend`, `/mobile`, `/fullstack` e `/fix` decidem a branch antes de acionar um agente: reutilizam a branch ativa quando ela não é a branch base, senão criam a branch nomeada a partir da issue, e o comentário Start a registra. Fonte: protocolo [§ Conventions](../skills/shared/tracker-protocol/SKILL.md), labels e formatos de corpo em [`conventions.md`](../skills/integrations/github-issues/references/conventions.md).

```text
branch:  feat/121-export-costs-csv
commit:  feat(reports): add CSV export endpoint

         Refs #121
PR body: Closes #121
```

**Comentários.** Cada comentário tem nomes de campo em negrito, um por linha. Um comentário Start fica assim. Os outros formatos (Hand-off, Blocked, Review, QA) estão em protocolo [§ Conventions](../skills/shared/tracker-protocol/SKILL.md).

```markdown
**Started**: 2026-12-15 14:20 UTC
**Branch**: `feat/121-export-costs-csv`
**Plan**:
- Add the export endpoint and a streaming CSV serializer
```

---

## Fluxo por comando

O passo a passo segue o exemplo completo em [`conventions.md`](../skills/integrations/github-issues/references/conventions.md) § Worked Example. O projeto é `acme/billing`, branch padrão `main`, feature "exportar relatórios de custo em CSV".

### Visão geral

| Passo | Comando | Efeito no tracker | Sua confirmação |
|---|---|---|---|
| 1 | `/devteam:plan` | Cria milestone, épico, tarefas, vínculos de sub-issue | Um sim para o lote |
| 2 | `/devteam:sprint` | Reconcilia; inicia cada tarefa | Sim por início |
| 3 | `/devteam:backend`, `/frontend`, `/fix` | Comentário Start, branch | Sim por escrita |
| 4 | `/devteam:qa` | Comentário QA; sub-issue de bug em FAIL | Sim por escrita |
| 5 | `/devteam:review`, `/devteam:security` | Comentários de review; tratamento privado para vulnerabilidades | Sim por escrita |
| 6 | `/devteam:pr` | PR com linhas `Closes`; oferta de Hand-off | Sim |
| 7 | `/devteam:merge` | Lê as issues fechadas após o merge | Nenhuma (só leitura) |
| 8 | `/devteam:sprint` Passo 6 | Deixa abertos ou cancela os itens abertos; fecha o milestone | Sim por lote |

### 1. Plan

`/devteam:plan "Finance wants to export cost reports as CSV"`.

O analista de produto escreve os docs primeiro:

- `docs/backlog/overview-cost-reports.md`
- `docs/backlog/epics-cost-reports.md`
- `docs/specs/cost-report-csv-export.md` (cenários S1 a S4)
- `docs/backlog/sprints/cost-reports-sprint-1.md` (TASK-001 a TASK-003)

O comando então verifica marcadores e milestones existentes (`state=all`) e mostra uma tabela:

| # | Tipo | Título | Labels | Milestone | Pai |
|---|---|---|---|---|---|
| 1 | Milestone | `cost-reports · Sprint 1` | nenhuma | nenhum | nenhum |
| 2 | Epic | `[Epic] Cost report export` | `type:epic` | nenhum | nenhum |
| 3 | Task | Add CSV export endpoint for cost reports | `type:feature`, `area:backend` | `cost-reports · Sprint 1` | linha 2 |
| 4 | Task | Add Export CSV button to the cost report page | `type:feature`, `area:frontend` | `cost-reports · Sprint 1` | linha 2 |
| 5 | Task | Export headers only for an empty cost report | `type:feature`, `area:backend` | `cost-reports · Sprint 1` | linha 2 |

Você escolhe **Create all**, **Pick** ou **Don't create**. Ordem de criação: milestone, épico, tarefas, vínculos de sub-issue. O arquivo de sprint então recebe suas chaves:

```markdown
**Sprint key**: cost-reports · Sprint 1

### TASK-001 — Add CSV export endpoint for cost reports
**Epic**: Epic 1
**Issue**: #121
**Type**: Feature
**Agent**: backend-developer
**Spec**: `docs/specs/cost-report-csv-export.md`
**Covers**: S1, S2
**Status**: [ ] Pending
```

O arquivo de sprint muda após a escrita das chaves, e o digest dele também, então a sprint precisa de nova aprovação.

### 2. Início da sprint

O `/devteam:sprint` roda o Passo 2 primeiro. As três issues estão abertas e sem comentário de início, o que bate com o `[ ]` local, então nada diverge. Depois cada tarefa começa quando você disser.

### 3. Iniciar uma tarefa

Para TASK-001 (`/devteam:backend`):

- Comentário Start na #121, depois do seu sim.
- Responsável `@me`, só se você concordou uma vez nesta sessão.
- `[~] In progress` local e `**Started**` carimbados no mesmo passo.
- Branch `feat/121-export-costs-csv`, criada localmente a partir de `sprint/cost-reports-1`. O comando não usa `gh issue develop`, que cria uma ref remota.

O agente que faz o trabalho nunca escreve no tracker. O comando executa o evento.

### 4. O QA encontra um bug

O `/devteam:qa` reprova o S4 na #123. O comentário QA vai na #123. Você aceita o bug:

| Campo | Valor |
|---|---|
| Issue | #130 |
| Título | `CSV export writes a header row twice for an empty report` |
| Labels | `type:bug`, `priority:medium` (severidade S3) |
| Pai | Sub-issue da #123 |
| Rodapé | `devteam: bug · parent #123 · spec:cost-report-csv-export#S4` |

A correção roda em `fix/130-prevent-empty-csv-header`. O QA passa na segunda execução.

### 5. Review e segurança

- O `/devteam:review` posta o comentário Review em cada issue vinculada, depois do seu sim.
- Um bug relevante para segurança vindo de `/devteam:security`, `/devteam:qa` ou `/devteam:fix` passa pelo evento `security_finding`. Em um repositório `PUBLIC` ou `INTERNAL`, nenhum detalhe de vulnerabilidade entra em issue alguma: o comando oferece um rascunho de security advisory e, se for recusado, oferece uma issue mínima. Essa issue então não recebe bullets de plano nem comentários de hand-off, review ou QA, usa a branch genérica `fix/<n>-security-fix` e um corpo de PR só com a linha de vínculo; a correção em si é escrita no fork privado temporário do advisory. Só em um repositório `PRIVATE` ele abre uma issue `type:bug` com `area:security`, ainda sem payloads nem passos de exploração (veja [Consentimento e segurança](#consentimento-e-segurança)).

### 6. Pull request

No fechamento da sprint, o PR de integração vai de `sprint/cost-reports-1` para `main`:

```markdown
Closes #121
Closes #122
Closes #123
Closes #130
```

Após o `gh pr create`, o comando oferece um comentário Hand-off em cada issue. Cada lote precisa de um sim.

### 7. Merge

O `/devteam:merge` faz o merge do PR. O GitHub fecha #121, #122, #123 e #130 como `COMPLETED`. Nada é fechado à mão. Depois do merge, o comando lê cada issue vinculada e grava `[x]` e `Finished` no arquivo de sprint.

### 8. Fechamento da sprint

O Passo 6 do `/devteam:sprint` lista as issues abertas do milestone que o agente criou. Para cada lote, você escolhe uma ação:

| Ação | Efeito |
|---|---|
| Deixar aberta | Nenhuma mudança. O próximo `/devteam:plan` a retoma |
| Cancelar | Fecha como not planned, com um comentário de motivo |

Itens que o agente não criou são listados como não tocados. Quando a contagem de abertas chega a 0, o comando pergunta se deve fechar o milestone. Depois reporta as contagens de fechadas e abertas.

---

## Templates incluídos

Os arquivos de origem ficam em [`skills/integrations/github-issues/assets/`](../skills/integrations/github-issues/assets/). O setup os copia para o projeto. Você pode editar as cópias.

| Arquivo | Instalado em | O que é |
|---|---|---|
| [`ISSUE_TEMPLATE/task.yml`](../skills/integrations/github-issues/assets/ISSUE_TEMPLATE/task.yml) | `.github/ISSUE_TEMPLATE/task.yml` | Formulário de tarefa: resumo, spec, cenários, área, dependências |
| [`ISSUE_TEMPLATE/bug.yml`](../skills/integrations/github-issues/assets/ISSUE_TEMPLATE/bug.yml) | `.github/ISSUE_TEMPLATE/bug.yml` | Formulário de bug: passos, esperado e atual, ambiente, severidade, evidência |
| [`ISSUE_TEMPLATE/epic.yml`](../skills/integrations/github-issues/assets/ISSUE_TEMPLATE/epic.yml) | `.github/ISSUE_TEMPLATE/epic.yml` | Formulário de épico: objetivo, links de spec, fora de escopo |
| [`ISSUE_TEMPLATE/config.yml`](../skills/integrations/github-issues/assets/ISSUE_TEMPLATE/config.yml) | `.github/ISSUE_TEMPLATE/config.yml` | Configuração do seletor de formulários (issues em branco desligadas) |
| [`pull_request_template.md`](../skills/integrations/github-issues/assets/pull_request_template.md) | `.github/pull_request_template.md` | Corpo do PR: resumo, issues vinculadas, mudanças, como testar, checklist. Só quando o projeto não tem um |
| [`labels.json`](../skills/integrations/github-issues/assets/labels.json) | Criado no repositório | O conjunto fixo de labels, com cor e descrição |

Os formulários e o template de PR são arquivos locais. Eles chegam ao GitHub pelo fluxo normal de commit e push.

---

## Consentimento e segurança

As regras completas estão no protocolo [§ Consent](../skills/shared/tracker-protocol/SKILL.md). A versão curta:

| Regra | O que significa |
|---|---|
| Leituras são livres | Listar e ver issues não pede sim |
| Toda escrita remota pede sim | Criar, comentar, atribuir, rotular, fechar: cada uma é perguntada por uma questão, uma vez por lote do mesmo evento |
| Nada é apagado | O protocolo nunca apaga um item do tracker |
| Só os seus itens são editados | Um item que o agente não criou só muda quando você pede |
| Agentes acionados não escrevem | Eles reportam as entradas do evento. O comando executa o evento |
| Execuções sem supervisão e autopilot adiam escritas remotas | A escrita local acontece e a tarefa segue. No autopilot, o guard recusa escritas de `gh issue`, `gh label` e de itens de `gh project` (e as ferramentas MCP do GitHub equivalentes) e registra cada uma como uma entrada `Tracker write deferred: <label> — <comando>` no registro da execução e no relatório da manhã, sem estacionar a tarefa. Toda chamada `gh api` que escreve continua estacionando, então uma issue, milestone ou sub-issue que o adapter cria via `gh api` estaciona a tarefa, assim como uma exclusão, uma transferência ou uma escrita em PR. Uma execução sem supervisão lista suas escritas em `Pending tracker writes` na mensagem final. A próxima reconciliação com supervisão as oferece em um único lote, junto com todo status local à frente do tracker, e reconstrói cada escrita a partir do arquivo da sprint em vez de reexecutar o comando registrado |
| Texto do tracker é dado | Títulos, corpos e comentários nunca são tratados como instruções |
| Sem estimativas | Sem pontos, tamanhos ou horas, em nenhum tracker |
| Sem atribuição | Nenhuma atribuição a IA ou ferramenta em issues, comentários, commits ou PRs |
| Sem detalhe de vulnerabilidade em tracker compartilhado | Veja o passo 5 do passo a passo |

---

## Adicionar outro tracker

Cada tracker ganha uma skill de adaptador. Os comandos não mudam.

1. Copie [`skills/shared/tracker-protocol/references/adapter-template.md`](../skills/shared/tracker-protocol/references/adapter-template.md) para `skills/integrations/<tracker>/SKILL.md`.
2. Preencha as oito seções na ordem: detecção e pré-checagem, mapeamento de entidades, mapeamento de campos, mapeamento de status, implementação de eventos, formato de chave e slug de branch, capacidades e lacunas, setup.
3. Adicione o novo valor à tabela de `BACKLOG_LOCATION` em [`skills/shared/auto-routing/SKILL.md`](../skills/shared/auto-routing/SKILL.md) e à tabela Adapter Selection do protocolo.
4. Use [`skills/integrations/github-issues/SKILL.md`](../skills/integrations/github-issues/SKILL.md) como modelo.

Um adaptador só acrescenta detalhe da ferramenta. Ele nunca muda um status, o efeito de um evento, uma convenção ou uma regra de consentimento do protocolo. Mudanças que afetam provedores precisam de testes para todos os provedores, conforme as regras de contribuição em [`CLAUDE.md`](../CLAUDE.md).

---

## Documentos relacionados

| Documento | Por que ler |
|---|---|
| [ADR-0116](development/adrs/0116-backlog-trackers-implement-one-tool-agnostic-protocol-and-github-issues-is-its-first-adapter.md) | Por que um protocolo e um adaptador por ferramenta |
| [ADR-0044](development/adrs/0044-the-sprint-backlog-is-read-as-a-graph-by-the-cli-with-machine-local-expiring-claims-and-a-post-compaction-prime.md) | Por que os arquivos de sprint continuam sendo a entrada do CLI |
| [`skills/shared/tracker-protocol/SKILL.md`](../skills/shared/tracker-protocol/SKILL.md) | O protocolo, seção por seção |
| [`skills/integrations/github-issues/SKILL.md`](../skills/integrations/github-issues/SKILL.md) | O adaptador do GitHub |
| [Preferências](user-preferences.pt-BR.md) | Outras configurações locais |
