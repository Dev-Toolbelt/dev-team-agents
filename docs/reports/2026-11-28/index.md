# Auditoria Guardiã — 2026-11-28

**Data:** 2026-11-28 · **Baseline:** `HEAD` = `efcce59` · **Baseline anterior:** `17bfb26`

> **O achado principal deste pass é que o conjunto verificável do banco caiu de 22 para 7 entradas
> em uma semana, e a causa é a rotação, não a execução.** `e2acb36` (2026-11-24) moveu a seção de
> 2026-08-21 para `_index-archive-2026-Q3.md` e a rotação da seção de 2026-08-28 estava no disco
> durante este pass. As marcas ✅ foram com elas. A Fase 0 deste prompt lê `_index.md`, não o
> arquivo morto: toda marca de execução arquivada sai do alcance do Modo Guardião **para sempre**,
> sem nunca ter sido verificada. Dos 7 que sobraram, 3 já carregavam anotação 🟡 de passes
> anteriores — daí os 57,1% de confirmação, o pior placar do banco, por aritmética e não por
> qualidade. A rotação foi desenhada para controlar o tamanho do índice e tem o efeito colateral de
> apagar a memória de verificação; o fingerprint que descreve o helper
> (`auto-archive-index-appends-archive-before-index-rewrite-no-rollback`, HIGH, aberto) trata do
> rollback, não disto.

---

## Método

Pass de auditoria guardiã em três metades: verificar o que passes anteriores afirmam ter
implementado, revalidar os achados ainda abertos, e descobrir achados novos. Toda evidência é
`path:linha` + trecho citado, relocalizada no `HEAD` atual — números de linha de relatórios antigos
foram tratados como obsoletos por padrão.

**Árvore suja durante todo o pass:** 58 arquivos modificados e 9 não rastreados (1.555 inserções
fora do `HEAD`), incluindo `scripts/install.sh`, `agents/frontend-test-specialist.md`,
`agents/qa-specialist.md`, `CLAUDE-md/*` e o par `docs/reports/_index.md` +
`_index-archive-2026-Q3.md`. **Toda evidência foi lida de `git show HEAD:<path>` e
`git grep … HEAD --`**, nunca do disco — o mesmo protocolo dos passes de 2026-10-24 e 2026-11-07.

**Nota de método de 2026-10-17 aplicada aos 7 itens da Fase 1:** o campo `alvo:` nomeia o arquivo
que *descreve* o problema, não o que foi corrigido; a janela de commit foi aberta contra o conjunto
de arquivos que a remediação tocaria.

**Plan Gate (regra 7):** este pass rodou sob invocação agendada e desassistida, com a instrução
"execute exatamente o que tem lá e depois faça o commit e push" — lida como o "pode executar
direto" que a regra prevê. Nenhum plano foi submetido a aprovação prévia; registrado aqui para que
a leitura do pass saiba disso. A condição está registrada no banco como
`flow-prompt-auditoria-interactive-plan-gate-unsatisfiable-in-unattended-run` (aberto).

**Delta desde `17bfb26`:** 65 commits, 130 arquivos, 6.003 inserções / 930 remoções.
Concentração: `docs/brand` (16), `app/src` (13), `scripts/lib` (12), `docs/reports` (9),
`docs/development` (9), `skills/shared` (8), `skills/mobile` (8), `commands/` (6), `agents/` (5).
A superfície autoral do delta são cinco comandos novos (`brief`, `brand`, `briefing`,
`design-system`, `layout`), três skills novas de design/briefing, a skill
`store-submission-compliance`, o empacotamento Windows/winget e cinco releases do app.

---

## Fase 1 — Cobertura e placar

**7 de 7 verificados (100%).** O conjunto verificável (✅ + ⚠️) tem 7 entradas, bem abaixo do
limiar de 60: nenhuma amostragem foi necessária.

| Marca verificada | Quantidade |
|---|---|
| ✅ **Feito** | 4 |
| 🟡 **Parcialmente feito** | 3 |
| 🔴 **Não feito** | **0** |

**57,1% confirmado · 0% reaberto novo.** As 3 divergências 🟡 (`install.sh:24` sem guarda,
`install.sh` nunca executado em CI, 17 ações em tag major mutável) já carregavam anotação de
2026-11-07 e 2026-11-21 e foram reconfirmadas sem mudança de número. **Nenhuma marcação nova foi
reaberta** — o pass volta a zero depois dos 4,5% de 2026-11-21.

A única marca 🔴 do banco foi reverificada e **segue 🔴, agravada**:
`docs/reports/_index.md:23-26` afirma que `helpers/archive-index.sh` "has no trigger … so rotation
has never run", e no `HEAD` as duas metades são falsas —
`scripts/hooks/stop/99b-archive-index.sh` dispara o helper, **e a rotação rodou** (`e2acb36`).

## Fase 1b — Mortalidade

**93 de 93 verificados (100%). Mortalidade: 0% — 0 🟢, 0 ⚰️.**

Método em duas camadas: os 76 caminhos distintos de `alvo:` foram testados com `git cat-file -e`
(**76 de 76 existem**), e todos os caminhos citados em cada linha aberta — não só o `alvo:` —
foram cruzados com os 130 arquivos do delta. **22 dos 93 achados abertos (24%) tiveram pelo menos um
arquivo citado tocado** e foram reverificados um a um: **os 22 seguem reproduzindo.** Os 71
restantes não tiveram arquivo citado algum tocado em 65 commits.

**4 fingerprints abertos mediram diferente:** `docs/wiki/README.md` 27.768 → **29.148 B** (pior,
2,1× o registro original, 5% em sete dias); a tabela de rota do `orchestrator` de 10 de 42 para
**10 de 47** (pior — os 5 comandos novos não entraram); `canonical-facts` de 285 para 281 arquivos
de terceiros (melhor em 4, sem mudança estrutural); e
`skill-orchestration-spawn-integrity-unreachable-from-devteam-commands` de "zero dos 34 comandos"
para **8 de 47** que a citam em prosa — melhor, e é o pai de um dos achados novos.

O zero não é imobilidade: o delta foi o 4º maior dos últimos seis passes e tocou um quarto dos
alvos abertos sem corrigir nenhum.

---

## Achados originais por eixo

| Eixo | Originais | Nota |
|---|---|---|
| A — Agnosticismo de stack | **0** | `129 hits → 13 candidatos → 0 violações`. **7º zero em 8 passes.** Varredura complementar nos 5 comandos novos: 0 hits |
| B — Referências e consistência | **0** | 174 de 174 referências de skill resolvem; 4 helpers limpos; as 2 divergências de tabela de comando já estão abertas |
| C — Fluxos e comandos | **1** | 1 MEDIUM-HIGH |
| D — Agentes e skills | **1** | 1 MEDIUM-HIGH |
| E — Economia de tokens | **1** | 1 MEDIUM |
| **Total** | **3** | |

### Severidade

| Severidade | Quantidade |
|---|---|
| HIGH | 0 |
| MEDIUM-HIGH | 2 |
| MEDIUM | 1 |
| LOW-MEDIUM | 0 |
| LOW | 0 |

---

## Os 3 achados

### 1. MEDIUM-HIGH — duas listas de exceção ao plan gate, divergentes, nenhuma cruzada

`flow-plan-mode-exempt-list-diverges-from-documented-plan-gate-exceptions` ·
alvo `helpers/agent-lint.sh` · [relatório](03-fluxos-e-comandos.md)

`agent-lint.sh:373` isenta sete comandos do gate de plan-mode por allowlist hardcoded
(`architect review commit learn explain rule pr`); `CLAUDE-md/commands.md:66` declara que só
`review` e `explain` têm corpo sem passo de plan gate. Cinco comandos são isentos sem constar do
documento, e um deles — `architect` — está declarado `plan_gate: "required"` em
`commands.json:26` com 52 linhas e zero menções a plano. O gate que deveria pegar exatamente isso
existe, roda blocking em todo `Stop`, e passa limpo pela allowlist.

### 2. MEDIUM-HIGH — bloco PLAN GATE em 22 comandos, oito variantes, cláusula de relay ausente em 15

`flow-plan-gate-block-22-commands-eight-variants-no-canonical-home` · alvo `commands/plan.md` ·
[relatório](04-agentes-e-skills.md)

13.561 B em 22 dos 47 comandos, em **oito textos distintos**. A variante de `plan.md` (747 B)
carrega duas cláusulas que a variante dos 15 comandos de execução (578 B) não tem: o relay da
aprovação por sub-agente (§ Sub-agent Question Relay) e a equivalência com o gate de saída de
estágio do layout gated. Os 15 são justamente os que spawnam sub-agentes para escrever arquivos, e
os cinco comandos novos deste delta nasceram copiando a variante incompleta.

### 3. MEDIUM — frase do run-banner verbatim em 30 comandos, 11,5 KB, com casa canônica escrita

`token-run-banner-sentence-verbatim-in-30-commands-11-5kb` ·
alvo `skills/architecture/orchestration/SKILL.md` · [relatório](05-economia-tokens.md)

A frase de 384 B existe como blockquote canônico em `orchestration/SKILL.md:303-304`, sob
§ Spawn Integrity check 3, e está copiada verbatim em 30 dos 47 comandos — 11.520 B, ~2.900 tokens,
pagos a cada invocação e duas vezes nos quatro pares de comando que rodam o fluxo de outro comando.
Refina o fingerprint que mede a ausência de alcance da skill: um dos cinco checks já alcança 30
superfícies, por cópia.

---

## Descartados por duplicação

**18 candidatos avaliados, 15 descartados, 3 registrados.**

| Candidato | Porta | Fingerprint colidido |
|---|---|---|
| `commands/audit.md:48` — stack Docker sem gate de compose | **3** | `flow-audit-step2-unconditional-docker-stack-ignores-isolate-pref-compose-gate` |
| `commands/audit.md:118,120` — Redis/CDN/Docker no prompt de spawn | **3** | `flow-audit-command-devops-analysis-prompt-names-redis-cdn-docker-inside-spawn-instruction` |
| `agents/frontend-test-specialist.md:144-156` — jest/vitest/`sonar.javascript` | **1** | `agent-frontend-test-specialist-sonarqube-coverage-block-hardcodes-jest-vitest-commands-…` |
| `agents/devops-specialist.md:46-56` — "Primary: Docker" | **5** | já no conjunto aberto |
| `agents/devops-specialist.md:134` — checklist Docker sem condicional | **5** | já no conjunto aberto |
| `agents/database-specialist.md:83` — "RLS (default for PostgreSQL)" | **5** | já no conjunto aberto |
| `agents/frontend-developer.md:3` — frameworks na frontmatter | **5** | já no conjunto aberto |
| `agents/mobile-developer.md:152` — matriz de 5 runners | **5** | `agent-mobile-developer-routing-rules-restates-five-runner-matrix` |
| `agents/product-analyst.md:164-171` — gate Docker + sonda inline | **5** | `agent-product-analyst-step6-gates-isolated-infra-on-docker-and-inlines-compose-probe` |
| `CLAUDE-md/preferences.md:48` — registro de espelhos errado nos dois sentidos | **5** | `docs-sync-preferences-retire-checklist-restates-mirror-list-omits-docs-pair-…` |
| READMEs omitem `install` e `down` da tabela de comandos | **5** | `docs-sync-readme-command-table-omits-devteam-install-in-both-languages` |
| `CLAUDE-md/commands.md:38` — linha de `/devteam:security` sem FULL AUDIT MODE | **5** | `docs-sync-commands-md-security-row-omits-full-audit-mode-spawns` |
| `render_provider.py:87-95` — `apply_path_rewrites` sobre mapas vazios | **3** | `flow-path-rewrites-move-docs-development-but-shipped-scripts-hardcode-it` |
| `seo-optimization/SKILL.md` 25.107 B em 3 gates de spawn | **5** | `token-seo-detection-signals-costs-25kb-skill-load-at-three-spawn-gates` |
| `interaction-patterns` carregada pelos 5 comandos novos (24 → 29) | **3** | `token-interaction-patterns-209-lines-loaded-unconditionally-by-24-commands-…` |

**5 candidatos não foram promovidos a achado** por não estarem sob seção de comportamento ou por
delegarem a regra corretamente: `agents/frontend-developer.md:91` (`e.g.` ilustrativo),
`commands/up.md:2-3` (nome de modo definido em § Discovery Order), `commands/mobile.md:21,28`
(roteamento por stack detectada), `commands/devops.md:2,14` (descrição e roster),
`commands/briefing.md` (delegação explícita do plan gate a `/devteam:plan`).

### 7 premissas refutadas pela própria evidência

1. `commands/briefing.md:16` referencia `commands/plan.md` → **resolve**: `commands` está em
   `KEEP_ROOT` (`scripts/install.sh:400`), e oito comandos usam a mesma convenção.
2. `commands/brand.md` resolve um doc `design-system` inexistente → **existe** como chave em
   `doc-layouts.json`, distinta de `design-system-full`.
3. `brand`/`design-system`/`layout` spawnam um "Design Mode" que o agente não tem → **tem**
   (`agents/ui-ux-designer.md:72,76,89`).
4. `commands/audit.md` é achado novo do delta → **não foi tocado** desde `17bfb26`.
5. O par `up`/`down` acopla o comando a Docker → `docker` é **nome de modo** resolvido em
   § Discovery Order.
6. Algum comando ou skill novo do delta ficou fora de uma superfície de registro → **nenhum**:
   `commands.json`, `CLAUDE-md/commands.md` e os dois READMEs têm os cinco, e `orphan-skill-scan`
   está limpo.
7. A divergência entre a varredura do disco e a do `HEAD` inflaria a contagem do Eixo A → **as duas
   dão 129**.

---

## Gates

```
$ bash helpers/orphan-skill-scan.sh      → orphan-skill-scan: clean ✓
$ bash helpers/orphan-template-scan.sh   → orphan-template-scan: clean ✓
$ bash helpers/agent-lint.sh             → agent-lint: clean ✓
$ bash helpers/size-limits.sh            → size-limits: clean ✓
                                           ⚠ CLAUDE.md: 603 lines (warning: 600, fails at 700)
```

A saída de `check-fingerprint-uniqueness.sh` e `archive-index.sh --dry-run` consta na seção de
atualização do banco, em `docs/reports/_index.md`.
