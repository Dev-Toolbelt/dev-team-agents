# Arquitetura do Harness

Como o Dev Team Agents funciona internamente: uma fonte canônica, múltiplos destinos de CLI, hooks compartilhados e adaptadores por provedor.

---

## Índice

- [Resumo](#resumo)
- [Fonte Canônica](#fonte-canônica)
- [Fluxo de Renderização e Instalação](#fluxo-de-renderização-e-instalação)
- [Saídas por Provedor](#saídas-por-provedor)
- [Commands, Agents e Skills](#commands-agents-e-skills)
- [Tiers de Modelo e Resolução](#tiers-de-modelo-e-resolução)
- [Hooks e Runtime Compartilhado](#hooks-e-runtime-compartilhado)
- [Autopilot (Execuções Noturnas)](#autopilot-execuções-noturnas)
- [Coexistência e Customização](#coexistência-e-customização)
- [Por Que Essa Estrutura Existe](#por-que-essa-estrutura-existe)
- [Documentos Relacionados](#documentos-relacionados)

---

## Resumo

Dev Team Agents é um harness multi-provedor. O repositório não armazena três implementações independentes para Claude Code, opencode e Codex. Em vez disso, ele armazena uma única fonte canônica e renderiza as saídas específicas de cada provedor no momento da instalação.

Essa separação é deliberada:

- Conteúdo e comportamento vivem uma vez em `agents/`, `commands/`, `skills/`, `templates/` e `scripts/hooks/`.
- Adaptadores de provedor vivem em `scripts/lib/*.json`.
- Os instaladores materializam apenas a árvore de arquivos que cada CLI espera.
- Os hooks chamam os mesmos dispatchers shell independentemente do provedor.

---

## Fonte Canônica

Estes diretórios são a fonte da verdade:

| Caminho | Responsabilidade |
|---------|------------------|
| `agents/` | Prompts de papel e regras comportamentais dos agentes |
| `commands/` | Entrypoints dos commands e prompts de orquestração |
| `skills/` | Instruções compartilhadas e reutilizáveis |
| `templates/` | Templates de saída reutilizáveis |
| `scripts/hooks/` | Dispatchers de hooks de ciclo de vida e helpers |
| `scripts/lib/tiers.json` | Mapeamento de tier para modelo por provedor |
| `scripts/lib/tool-map.json` | Mapeamento de convenções de ferramentas por provedor |
| `scripts/lib/command-map.json` | Mapeamento de commands/entrypoints por provedor |
| `scripts/lib/commands.json` | Metadados dos commands, incluindo tiers |

Nada nesses diretórios-fonte deve ser duplicado por provedor.

---

## Fluxo de Renderização e Instalação

O fluxo interno tem duas fases:

1. `scripts/render-provider.sh` lê a fonte canônica e renderiza artefatos específicos do provedor.
2. O instalador de cada provedor posiciona ou linka esses artefatos onde o CLI espera encontrá-los.

Fluxo em alto nível:

```text
fonte canônica
  -> render-provider.sh
  -> arquivos específicos do provedor
  -> instalador do provedor
  -> integração local ao projeto
```

A etapa de renderização é propositalmente leve: Python puro com biblioteca padrão apenas.

---

## Saídas por Provedor

Cada provedor recebe uma forma diferente, mas com a mesma intenção:

| Provedor | Forma de saída |
|----------|----------------|
| Claude Code | `.claude/agents/`, `.claude/commands/devteam/`, `.claude/skills/`, `.claude/settings.json` |
| opencode | `.opencode/agents/`, `.opencode/skills/`, cola de plugin/runtime |
| Codex | `.codex/agents/*.toml`, `.codex/skills/devteam-*/SKILL.md`, `.codex/hooks.json` |

Ponto-chave: o fonte não é reescrito manualmente para cada CLI. A camada de render/instalação faz essa adaptação.

---

## Commands, Agents e Skills

O harness é dividido em três camadas de orquestração:

| Camada | Propósito |
|--------|-----------|
| Commands | Entrypoints voltados ao usuário como `/devteam:plan` ou `$devteam-plan` |
| Agents | Executores especializados como `backend-developer` ou `technical-writer` |
| Skills | Regras compartilhadas usadas por commands e agents |

É por isso que nomear papéis funciona nos CLIs suportados: os arquivos específicos de cada provedor são renderizados da mesma fonte canônica, então o comportamento permanece alinhado mesmo quando o formato do arquivo muda.

No Codex especificamente, o entrypoint local ao projeto é o caminho por skill gerado `$devteam-<name>` via `.codex/skills/devteam-*/SKILL.md`. Essa skill é apenas orquestração; os agentes renderizados em `.codex/agents/*.toml` são quem aplicam a política de modelo e esforço do lado do provedor.

---

## Tiers de Modelo e Resolução

Commands e agents não fixam modelos de provedor diretamente como fonte principal da verdade. Eles declaram tiers como `reasoning`, `backend-exec`, `frontend` e `repetitive`.

A resolução funciona assim:

| Etapa | Resultado |
|-------|-----------|
| O command ou agent declara um tier | A intenção é expressa de forma neutra ao provedor |
| `tiers.json` mapeia o tier por provedor para uma lista ordenada de prioridades | O renderizador escolhe o primeiro modelo que o catálogo local reporta como disponível |
| A renderização/instalação aplica as convenções do provedor | O artefato final carrega a informação correta de modelo |

Quando nenhuma entrada está disponível (ou o catálogo não pode ser lido), o índice 0 é usado com um aviso. Veja [docs/providers.md](providers.md#tier--model-id) para as sondagens e os modelos primários atuais.

É assim que um mesmo comportamento pode mapear para modelos concretos diferentes em Claude Code, opencode e Codex sem editar o corpo de cada prompt.

### Seleção de modelo por command

Todo command declara um tier em `scripts/lib/commands.json`.

- Em opencode e Codex, esse tier vira um modelo concreto no momento da instalação.
- Em Claude Code, os corpos dos commands são symlinkados como estão, então a seleção de tier só chega até o command por uma chave `model:` no frontmatter.
- Essa chave `model:` é usada intencionalmente apenas nos commands `repetitive`, como `docs`, `pr`, `push`, `commit`, `learn`, `update`, `symlinks` e `health-check`.

O motivo é controle de custo. Um override `model:` em um command de planejamento substituiria silenciosamente o modelo escolhido na sessão atual. Um override barato em commands repetitivos só pode reduzir custo, nunca aumentá-lo inesperadamente.

---

## Hooks e Runtime Compartilhado

A integração por provedor difere, mas o comportamento de runtime converge para a mesma camada shell:

| Assunto | Implementação compartilhada |
|---------|-----------------------------|
| Início de sessão | `scripts/hooks/session-start.sh` |
| Lógica pré-tool | `scripts/hooks/pre-tool-use/` |
| Lógica de stop/fim de sessão | `scripts/hooks/stop/` |
| Utilitários auxiliares | `scripts/helpers/` e `scripts/lib/` |

A escolha importante de design é que os provedores chamam a mesma lógica de hook em vez de manter implementações duplicadas por CLI.

Isso também explica por que estado do usuário, como preferências, resumos de sessão e credenciais, é documentado como dado de runtime local ao projeto, e não como recurso específico de um provedor.

---

## Autopilot (Execuções Noturnas)

O autopilot permite que uma sessão com o usuário presente execute um plano aprovado enquanto ele está fora. Ele não amplia as execuções de workflow sem supervisão do ADR-0073: é um modo separado, descrito no [ADR-0089](development/adrs/0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md). As regras ficam em `skills/shared/autopilot/SKILL.md`; esta seção é a visão do usuário.

**Como uma execução começa.** Só o usuário inicia uma: digitando `/devteam:autopilot start`, ou digitando `/devteam:sprint`, `/devteam:architect` ou `/devteam:fullstack`, que continuam em autopilot depois que você aprova o plano (`--attended` desativa). `/devteam:backend`, `/devteam:frontend`, `/devteam:mobile` e `/devteam:refactor` o oferecem como uma escolha de Run mode quando o plano aprovado é grande o bastante; a regra está no Execution Strategy Gate da skill de orquestração. Pedir trabalho autônomo em linguagem natural gera uma pergunta: `Prepare it now` abre o pre-flight, `Work with me here` continua com você presente. Nenhuma das duas inicia uma execução por si só. O bloco de roteamento sempre carregado é versionado; o `/devteam:health-check` oferece para atualizá-lo nos projetos existentes.
**Forks no Autopilot: ainda não habilitado em nenhuma superfície.** Duas ou mais sprints podem rodar em forks da sessão, cada uma no Autopilot, quando uma superfície for habilitada (ADR-0133). Até lá a escolha é perguntada: forks com você presente, ou as sprints nesta sessão no Autopilot. `devteam autopilot surfaces --json` mostra o estado de cada superfície.

**Antes de sair.** Um pre-flight curto, com você presente, pergunta o que o plano vai perguntar de forma previsível e quanto tempo a execução pode durar, e termina em uma escolha: `Autopilot — local commits only`, `Autopilot — push the run branch`, `Autopilot — push the run branch and open a draft PR` ou `Run attended`. Essa escolha é a autorização: a execução registra o que você escolheu, e o `start` recusa qualquer autorização que você não escolheu. Digitar `/devteam:autopilot start` arma uma execução sem autorização. Estes ajustes são seus:

| Verificação | O que configurar |
|---|---|
| Modo de permissão do Claude Code | `acceptEdits` ou `auto`. Em `default`, cada pedido é negado e estacionado |
| Comandos de teste, lint e build | Permitidos, para a execução verificar o próprio trabalho |
| Hooks do Codex | Confiados em `/hooks`, com a política de aprovação em `never` |
| Configuração de permissões do opencode | Permite as edições e os comandos do plano. Um turno parado só continua pelo novo prompt do plugin; sem ele, a execução espera, ativa, até você voltar (modo degradado, veja [Provedores](providers.md)) |
| Máquina | Acordada durante todo o orçamento (e o Docker ativo quando o plano precisa de containers) |
| Remoto, antes de escolher um push | Proteção de branch na branch base, force-push recusado e um token restrito ao repositório. O pre-flight os recomenda e não os verifica |

**Perguntas e pedidos de aprovação.** Uma pergunta que os documentos do projeto respondem é respondida a partir deles e registrada. Uma escolha reversível adota a opção recomendada em um commit próprio, registrada com a confiança e como reverter. Tudo o que é arriscado é estacionado: aquela etapa e as que dependem dela esperam, e o trabalho independente continua. Pedidos de aprovação são negados e registrados, nunca aprovados.

**O que uma execução nunca faz.** Nunca faz merge na sua branch base, deploy, publicação ou release. Só faz push da própria branch ou abre um PR em rascunho quando a sua escolha concedeu isso, e só por `devteam autopilot push` e `devteam autopilot draft-pr`; uma sprint faz merge das branches das tarefas na própria branch de integração por `devteam autopilot merge`. Com várias sprints, a branch de cada sprint recebe o push e o seu próprio PR em rascunho. Durante uma execução, qualquer outro comando de shell ou ferramenta MCP que mencione push, merge, publish, deploy, release ou upload é negado e estacionado, mesmo um inofensivo. Essa proteção é de melhor esforço: ela barra um comando injetado ou equivocado, não um agente que a contorna com um script ou um arquivo que ele mesmo escreveu na sua conta. São as proteções do lado do servidor, na tabela acima, que mantêm a sua branch base segura.

**Enquanto roda.** A sessão informa até que horas a execução vai rodar e em qual branch. Para parar, revisar ou mudar algo, escreva qualquer mensagem na sessão. Isso pausa a execução e mostra as opções como perguntas, que você responde escolhendo uma.

**Quando pausa ou termina.** Uma execução pausada pergunta uma vez por pausa, e de novo quando você toca no assunto. Uma execução que terminou com decisões para revisar pergunta o que fazer em seguida: revisar as decisões, continuar os passos restantes, abrir um pull request ou não fazer nada agora. Uma execução encerrada pelo hook `Stop` (o tempo acabou, atingiu o máximo rígido ou parou de avançar) ganha um turno de encerramento: o agente escreve o relatório e faz a mesma pergunta, com o motivo em palavras simples. Uma execução com `orchestration_id` não faz nenhuma dessas perguntas: a sessão raiz relata. Relatórios e perguntas não citam nenhum comando. Os comandos digitados (`/devteam:autopilot review`, `stop`, `resume`) continuam funcionando e permanecem nas tabelas de referência.

**De manhã.** A execução termina com um relatório (`devteam autopilot report`) e uma notificação (`autopilot.finished`, veja [Notificações](notifications.pt-BR.md)). `/devteam:autopilot review` percorre as decisões uma a uma para você aceitar, alterar ou reverter cada uma.

**Limites.** No Codex sem uma ferramenta de perguntas, as opções aparecem como lista numerada, e retomar exige o `$devteam-autopilot resume` digitado. No opencode, o turno de encerramento ainda não foi confirmado em uma sessão real. Com a sessão fechada, só a notificação dispara, e nada abre a pergunta sozinho. Pedir o status da execução depois (`/devteam:autopilot`) oferece a revisão.

**Onde fica o log.** O registro da execução e o log de decisões são locais da máquina (`autopilot-runs/` na pasta da máquina do projeto no store) e são escritos apenas por `devteam autopilot`. Não fazem parte da memória do projeto e não são sincronizados entre máquinas.

---

## Coexistência e Customização

Dev Team Agents é uma camada base. As convenções do seu projeto sempre têm precedência: `CLAUDE.md` -> `AGENTS.md` -> `.agents/<agent-name>.md`. Se seu projeto diz usar tabs, os agentes usam tabs.

Não modifique arquivos dentro de `.dev-team-agents/` diretamente. Eles são artefatos gerenciados da instalação e podem ser sobrescritos em uma atualização. Faça overrides no nível do projeto:

```bash
.agents/backend-developer.md         # override por agente
CLAUDE.md                            # regras globais para todos os agentes
docs/development/code-standards.md   # padrões de código usados pelos reviewers
```

---

## Por Que Essa Estrutura Existe

Essa estrutura resolve quatro problemas:

- Consistência: o comportamento muda uma vez, não três.
- Portabilidade: um novo provedor precisa basicamente de metadados adaptadores e um instalador.
- Auditabilidade: política de modelo, política de hooks e roteamento de commands ficam centralizados.
- Custo de manutenção: correções aterrissam na fonte canônica em vez de derivarem em múltiplas cópias.

Na prática, Dev Team Agents é menos um pacote de prompts e mais uma camada de tradução entre um sistema autorado uma vez e várias superfícies de execução.

---

## Documentos Relacionados

- [README](../README.pt-BR.md)
- [Notas de Provedores](providers.md)
- [Referência de Agentes](agents.pt-BR.md)
- [Preferências do Usuário](user-preferences.pt-BR.md)
- [Referência de Credentials](credentials.local.pt-BR.md)
