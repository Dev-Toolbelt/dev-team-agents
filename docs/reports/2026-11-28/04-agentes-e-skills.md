# Eixo D — Agentes e skills

**Data:** 2026-11-28 · **Baseline:** `HEAD` = `efcce59`

**1 achado original** (1 MEDIUM-HIGH).

---

## MEDIUM-HIGH

### O bloco PLAN GATE está restado em 22 comandos, em oito variantes divergentes, sem casa canônica

- **Fingerprint:** `flow-plan-gate-block-22-commands-eight-variants-no-canonical-home`
- **Alvo:** `commands/plan.md`
- **Evidência:** o bloco que abre com `**PLAN GATE — mandatory for every spawned agent:**` aparece
  em **22 dos 47** arquivos de `commands/`, somando **13.561 bytes**, em **oito textos distintos**
  (hash do bloco inteiro):

  | Variante | Bytes | Comandos |
  |---|---|---|
  | A | 578 | `backend`, `brand`, `brief`, `dba`, `design-system`, `design`, `devops`, `docs`, `fix`, `frontend`, `layout`, `mobile`, `qa`, `seo`, `tester` (15) |
  | B | 438 | `adr` |
  | C | 747 | `plan` |
  | D | 610 | `release-qa` |
  | E | 1.020 | `security` |
  | F | 641 | `setup` |
  | G | 866 | `spec` |
  | H | 569 | `sprint` |

  O conteúdo divergiu, não só o tamanho. `commands/plan.md:58` (variante C) — "`2. Present a
  structured plan following \`skills/shared/plan-mode/SKILL.md\` and wait for explicit user approval
  before executing any file operation, command, or decision — **a sub-agent returns that approval as
  an Open Decision (§ Sub-agent Question Relay). In the gated layout the stage's exit gate is that
  approval (doc-flow § Stages).**`". A variante A, nos 15 comandos, termina a mesma frase em
  "`… command, or decision.`": as duas cláusulas em negrito — relay da aprovação e gate de saída de
  estágio no layout gated — **não existem** nos 15, entre eles os cinco comandos novos do delta
  (`brand`, `brief`, `design-system`, `layout`) e todos os de execução (`backend`, `frontend`,
  `mobile`, `fix`, `dba`, `devops`).
  `commands/adr.md` (variante B, 438 B) é a mais curta das oito.
- **Problema:** a regra do plan gate não tem casa canônica. `skills/shared/plan-mode/SKILL.md`
  possui as peças (`:195` lê as preferências de worktree, `:259` traz a resposta ao "just do it"),
  mas o bloco de três itens que os comandos executam é texto próprio de cada comando, copiado 22
  vezes e já divergido em oito formas. Nenhum gate compara as cópias: `agent-lint.sh:384` só testa
  se o arquivo *menciona* `skills/shared/plan-mode/SKILL.md`, nunca o conteúdo do bloco.
- **Por que importa:** a cláusula que falta nos 15 é a que diz como um **sub-agente** devolve a
  aprovação — e os 15 são exatamente os comandos que spawnam sub-agentes para escrever arquivos.
  Em `commands/frontend.md` ou `commands/brand.md`, o agente spawnado lê "wait for explicit user
  approval" sem receber o mecanismo de relay (§ Sub-agent Question Relay) nem a equivalência com o
  gate de saída de estágio do layout gated. O resultado previsível é o sub-agente esperando uma
  aprovação que nunca chega a ele, ou decidindo sozinho. Cada comando novo nasce copiando a
  variante A — foi o que os cinco comandos deste delta fizeram — então a divergência se amplia a
  cada adição, sem gate que a pegue.
- **Proposta:** mover o bloco para `skills/shared/plan-mode/SKILL.md` como `## Command Plan Gate`
  com os três itens e as cláusulas de relay e de estágio, e substituir as 22 cópias por uma linha
  que aponte para a seção; estender `check_plan_mode_mirroring` para exigir essa linha (e a ausência
  do bloco literal) em todo comando com `plan_gate` em (`required`, `conditional`) fora de
  `PLAN_MODE_COMMAND_EXEMPT`.
- **Impacto positivo:** −13.561 B de `commands/` e uma só definição; as oito variantes convergem, e
  os 15 comandos de execução passam a receber a cláusula de relay que hoje só `plan.md` tem. Em
  token: o bloco é lido uma vez por invocação de comando, e a linha de ponteiro custa ~90 B contra
  438-1.020 B — ~85% de redução no trecho, nos 22 fluxos.
- **Impacto negativo / risco:** `plan-mode` é carregada por 7 agentes e já está registrada como
  grande demais (`token-plan-mode-skill-131-lines-loaded-by-7-agents-unconditionally`, aberto):
  somar o bloco à skill cresce um arquivo que 7 spawns pagam, para economizar em 22 comandos — a
  troca só fecha positiva se a seção entrar em `references/` com carga condicional. E as variantes
  E (`security`, 1.020 B) e G (`spec`, 866 B) carregam cláusulas específicas do seu fluxo: um merge
  descuidado perde regra, não duplicação.
- **Esforço:** Médio

---

## Verificações sem achado

- **Agentes acima do limite de linhas:** `size-limits: clean ✓`. `agents/product-analyst.md` segue
  em **exatamente 211 linhas** = `AGENT_LIMIT` (zero folga) e
  `agents/mobile-developer.md` em 191; o teto-sem-folga está registrado em
  `agent-three-at-exactly-211-line-ceiling-zero-headroom-for-additions` (aberto) — Porta 5.
- **Skill grande demais pedindo `references/`:** as três skills novas do delta já nascem com
  `references/`: `brand-design-system` (SKILL 7.023 B + 2 refs), `layout-flow-proposals`
  (8.676 B + 1 ref), `client-briefing` (8.143 B + 1 ref). Nenhuma passa de 9 KB no SKILL.md.
  Nenhum achado.
- **Cobertura faltante / sobreposição de responsabilidades nos comandos novos:** `brief` (negócio),
  `brand` (identidade visual), `design-system` (documento único), `layout` (propostas de fluxo) e
  `briefing` (planejar a partir do formulário) declaram a fronteira entre si em prosa explícita —
  `brand.md:19` ("The business briefing is `/devteam:brief`, a separate step that this command never
  runs"), `briefing.md:7` ("It generates no briefing document (that is `/devteam:brief`) and touches
  no visual identity (that is `/devteam:brand`)"). Sem sobreposição a reportar.
- **Contrato agente↔comando dos comandos novos:** `brand`, `design-system` e `layout` spawnam
  `ui-ux-designer` "in **Design Mode**", e o modo existe e é detectável —
  `agents/ui-ux-designer.md:72` (`## Mode Detection`), `:76`, `:89` (`## Design Mode`). Íntegro.

---

## Candidatos descartados neste eixo

| Candidato | Porta |
|---|---|
| `helpers/agent-lint.sh:374` — `PLAN_MODE_LOADERS` com 7 nomes contra 8 agentes que carregam a skill | **Porta 5** → `agent-orchestrator-missing-from-plan-mode-loaders-gate` (aberto) |
| `scripts/lib/devteam/review_triggers.py:17` — roster de revisores hardcoded em cinco lugares | **Porta 5** → `agent-review-agent-roster-hardcoded-in-five-places-no-canonical-home` (aberto) |
| `agents/product-analyst.md` carrega `client-briefing` em 1 única ocorrência, aninhada no gate de backlog | **Porta 5** → `agent-product-analyst-briefing-load-nested-under-backlog-output-gate` (aberto); re-verificado: segue 1 ocorrência |
| `skills/shared/git-workflow/SKILL.md:29-30` contra o `<context>/<brief-title>` do `worktree` | **Porta 5** → `skill-git-workflow-type-prefixes-vs-worktree-context-title-branch-naming` (aberto) |
| Bloco PLAN GATE duplicado — enquadrado como "formato de plano triplicado" | **Porta 3 contra si mesmo, resolvida a favor do registro**: `token-output-format-third-copy-of-plan-format-42-lines-nine-load-sites` (arquivado, aberto) trata do **formato** do plano em `output-format`, não do bloco de três itens dos comandos; alvo e remediação diferem, só a causa raiz (duplicação) coincide → 1 de 3, não é duplicata |
