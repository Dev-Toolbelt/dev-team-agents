# Eixo C — Fluxos, comandos e automação

**Data:** 2026-11-28 · **Baseline:** `HEAD` = `efcce59`

**1 achado original** (1 MEDIUM-HIGH).

---

## MEDIUM-HIGH

### A lista de isenção do gate de plan-mode isenta sete comandos, e a exceção documentada nomeia dois

- **Fingerprint:** `flow-plan-mode-exempt-list-diverges-from-documented-plan-gate-exceptions`
- **Alvo:** `helpers/agent-lint.sh`
- **Evidência:**
  - `helpers/agent-lint.sh:373` — "`PLAN_MODE_COMMAND_EXEMPT="architect review commit learn explain rule pr"`"
  - `helpers/agent-lint.sh:384-389` — o laço itera todo comando com `plan_gate` em
    (`required`, `conditional`), pula os da lista acima
    ("`case " $PLAN_MODE_COMMAND_EXEMPT " in *" $cmd "*) continue ;; esac`") e só então exige
    `skills/shared/plan-mode/SKILL.md` no corpo, com a mensagem
    "`runs a plan gate but no longer points at skills/shared/plan-mode/SKILL.md … (or add it to PLAN_MODE_COMMAND_EXEMPT)`"
  - `CLAUDE-md/commands.md:66` (§ *Exception — commands that do NOT require Plan Gate*) —
    "`Only /devteam:update, /devteam:symlinks, /devteam:health-check, /devteam:install, /devteam:push, /devteam:merge, /devteam:sync-rules, /devteam:version, /devteam:status, /devteam:up, /devteam:down and /devteam:insights are opt_out`" …
    "`/devteam:review and /devteam:explain are conditional and read-only by design (neither body carries a plan-gate step …), so in practice both execute directly`"
  - `scripts/lib/commands.json:26` — "`"architect": { "tier": "reasoning", "agent": "software-architect", … "plan_gate": "required", "interaction_mode": "required", "related": ["adr", "plan"] }`"
  - Medição no `HEAD`: dos sete isentos, **nenhum** cita `plan-mode` nem a string `PLAN GATE` no
    corpo — `architect` (`plan_gate: required`), `review`, `commit`, `learn`, `explain`, `rule` e
    `pr` (os seis `conditional`). `commands/architect.md` tem 52 linhas e zero ocorrências de
    "plan gate", "plan-mode", "plan_gate" ou "wait for explicit user approval".
- **Problema:** há duas listas de exceção ao plan gate, em arquivos diferentes, e elas não coincidem.
  A lista executável (`agent-lint.sh:373`) isenta sete comandos. A lista documentada
  (`CLAUDE-md/commands.md:66`) enumera doze `opt_out` — nenhum dos quais está na lista do lint — e
  depois declara, entre parênteses, que apenas `review` e `explain` têm corpo sem passo de plan
  gate. Cinco comandos (`architect`, `commit`, `learn`, `rule`, `pr`) são isentos pelo lint sem
  constar de nenhuma das duas afirmações do documento, e um deles (`architect`) está declarado
  `plan_gate: "required"` em `commands.json`. Nada cruza as duas listas: `agent-lint.sh` lê
  `commands.json` mas nunca `CLAUDE-md/commands.md`, e nenhum gate lê a seção de exceção.
- **Por que importa:** `architect` é um dos comandos de maior alcance — é a rota de arquitetura do
  `orchestrator` e `commands.json:26` o marca `plan_gate: required` + `interaction_mode: required`.
  O gate que deveria pegar "comando declara plan gate e o corpo não tem" existe, roda em todo
  `Stop` via `01-lint.sh`, e passa limpo porque `architect` está na allowlist. Quem ler a exceção
  documentada conclui que todo comando fora dos doze `opt_out`, menos `review` e `explain`,
  apresenta plano — e para cinco comandos isso é falso. Na prática `architect` só apresenta plano
  porque `software-architect` carrega `plan-mode` por conta própria: a garantia mudou de casa sem
  que nenhuma das duas listas registrasse a mudança, e se o agente parar de carregar a skill o
  `PLAN_MODE_LOADERS` pega o agente, mas nada pega o comando.
- **Proposta:** fazer `check_plan_mode_mirroring` derivar a isenção do documento em vez de
  hardcodá-la — ler os nomes da seção *Exception* de `CLAUDE-md/commands.md` e falhar quando a
  lista do lint e a do documento divergirem; enquanto isso não existir, acrescentar os cinco nomes
  ausentes à seção documentada, cada um com a linha que explica por onde a garantia chega
  (`architect` → o agente carrega `plan-mode`; `commit`/`pr`/`rule`/`learn` → gates próprios).
- **Impacto positivo:** a classe inteira "comando declara `plan_gate` e ninguém apresenta plano"
  passa a ter um gate que não pode ser silenciado por allowlist não documentada; elimina a
  afirmação falsa de `CLAUDE-md/commands.md:66`, que é a casa declarada do assunto.
- **Impacto negativo / risco:** parsear uma seção de markdown em `agent-lint.sh` acopla um gate
  blocking à formatação de um documento — uma reescrita da seção quebra o CI por motivo cosmético.
  O caminho mais barato (completar a lista documentada à mão) resolve a falsidade e **não** resolve
  o drift: duas listas seguem existindo, e a próxima isenção volta a divergir.
- **Esforço:** Baixo (completar o documento) · Médio (derivar a lista no gate)
- **Refina:** `auto-commands-json-plan-gate-field-has-no-consumer-and-no-validator-architect-declared-required-but-body-carries-no-plan-step`

  O pai (2026-09-18, arquivado, aberto) afirma duas coisas: que o campo `plan_gate` **não tem
  consumidor nem validador**, e que `architect` declara `required` sem passo no corpo. A primeira
  metade está hoje refutada — `helpers/agent-lint.sh:384` é o validador, e ele roda blocking. O
  sub-escopo estritamente contido que o pai não cobria: **o validador passou a existir e é satisfeito
  por uma allowlist hardcoded de sete nomes que nenhuma superfície documenta e nenhum gate cruza com
  a exceção publicada.** O pai pede um validador; este achado é sobre o validador que foi escrito.

---

## Candidatos descartados neste eixo

| Candidato | Porta |
|---|---|
| `commands/briefing.md` declara `plan_gate: "required"` e delega o gate inteiro a `/devteam:plan` | **Não promovido**: o corpo nomeia o gate e sua casa ("the PLAN GATE … is owned by `/devteam:plan` and applies unchanged"), e cita `skills/shared/plan-mode/SKILL.md`, satisfazendo o lint pelo caminho correto — delegação explícita, não lacuna |
| `scripts/lib/render_provider.py:87-95` mantém `apply_path_rewrites` chamada em 4 pontos sobre mapas sempre vazios | **Porta 3** → `flow-path-rewrites-move-docs-development-but-shipped-scripts-hardcode-it` (mesmo alvo, mesma causa raiz); registrado na verificação da Fase 1 como efeito colateral da remediação |
| `agents/orchestrator.md:46-50` roteia 10 de 47 comandos, agora com 5 comandos novos fora da tabela | **Porta 5** → `flow-orchestrator-route-table-covers-10-of-42-commands-no-gate` (aberto); re-medido na Fase 1b |
| `helpers/archive-index.sh` reduziu o conjunto verificável de 22 para 7 ao mover marcas ✅ para o arquivo morto | **Porta 3** → `token-archive-index-rotates-index-sections-only-report-directories-never-pruned` + `auto-archive-index-appends-archive-before-index-rewrite-no-rollback` (alvo e causa coincidem); o efeito sobre a Fase 1 está relatado como nota de método em `00-guardiao-verificacao.md`, não como achado |
| `commands/audit.md:48` dispara stack Docker sem gate de compose | **Porta 3** → `flow-audit-step2-unconditional-docker-stack-ignores-isolate-pref-compose-gate` (aberto) |
