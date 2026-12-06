# Eixo E — Economia de tokens — 2026-12-05

## Resultado: nenhum achado original neste eixo

O único candidato do eixo foi **fundido cross-eixo** no achado HIGH do Eixo C, por sobreposição de
remediação na Porta 3. A fusão está declarada nos dois lugares.

## O candidato fundido

**Custo da janela da Fase 0.** `sed -n '1,120p' docs/reports/_index.md` entrega **20.685 B**, dos
quais **16.121 B (78%) são a tabela Estatísticas** (`_index.md:45-78`) e **606 B são a legenda de
status** (`:106-120`) — a única parte normativa do bloco. O preâmbulo e a convenção de fingerprint
somam 2.277 B. A tabela cresce uma row por pass, e as rows recentes medem 1.999, 1.893 e 1.784 B.

- Atual → estimado: **20.685 B → ~4.600 B** por pass (−78%) se a janela entregasse preâmbulo,
  convenção e legenda sem a prosa histórica da tabela; ~5.100 tokens → ~1.150.
- Incide em: a Fase 0 de todo pass de auditoria, uma vez por pass. **Não incide em contexto de
  agente:** `grep -rl '_index.md' agents/ commands/ scripts/hooks/ helpers/` devolve só os quatro
  consumidores do banco — `helpers/check-fingerprint-uniqueness.sh`, `helpers/archive-index.sh` e
  os dois sub-scripts de Stop que os disparam (`03b-fingerprint-uniqueness.sh`,
  `99b-archive-index.sh`). Esses dois rodam em todo `Stop` do repositório, mas lêem o arquivo para
  contar slugs e rotacionar seções — nunca carregam o preâmbulo num prompt. Nenhum agente e nenhum
  comando o lê.

**Por que foi fundido e não registrado:** mesmo alvo (`docs/reports/_index.md` +
`_prompt-auditoria.md`) e remediação sobreposta — mover a legenda para fora da sombra da tabela, ou
dar teto à tabela, resolve tanto a truncagem determinística (Eixo C) quanto o custo. Dois dos três
atributos da Porta 3 coincidem. Registrar os dois seria inflar o placar com uma remediação só.

O custo isolado, além disso, é baixo demais para sustentar um HIGH por si: ~5.100 tokens uma vez por
pass, num pass que lê centenas de arquivos. É a **truncagem** que torna o tema grave, e ela é o
achado do Eixo C.

## Medições que sustentam o zero no resto do eixo

Os candidatos de economia que a árvore oferece hoje estão todos no conjunto aberto, e vários
**mediram pior** neste delta — o que entra na Fase 1b, não aqui (Porta 5):

| Tema aberto | Medição nova |
|---|---|
| Índice do wiki lido inteiro | `docs/wiki/README.md` = **48.335 B** (13.715 no registro, 3,52×), em 19 de 19 agentes que carregam `project-context` |
| Índice de skills no contexto | **183** skills, 185 entradas em `.claude/skills/` |
| Frase de banner verbatim | **35 de 54** comandos |
| `plan-mode` × `orchestration` duplicados | skill a 270 linhas, **8 agentes + 36 comandos** |
| Tabela § *Untrusted Content* duplicada | 374 linhas, separador órfão em `:314` |
| `orchestration/SKILL.md` | **432** linhas |
| `interaction-patterns/SKILL.md` | **425** linhas |

Nenhuma leitura de arquivo inteiro onde `grep`/`head` bastaria foi encontrada **nova** em
`agents/`, `commands/` ou `scripts/hooks/` neste delta. A superfície `autopilot` nova usa
`devteam autopilot prime` com teto declarado — `CLAUDE-md/cli.md:252`: "**Hook-facing.** At most
five lines" — e `scripts/hooks/session-start.sh:392` a consome por pipe, sem ler arquivo. Os hooks
novos saem cedo quando não há run ativo ("Every hook is silent and exits 0 when no run is active
and nothing matches", `docs/development/plan-autopilot-overnight-runs.md:95`). É o padrão que este
eixo pede, aplicado sem ser pedido.
