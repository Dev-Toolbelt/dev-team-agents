# Suggestion Index — Fingerprint Bank

This file is the **bank of audit fingerprints** for `dev-team-agents`. It guarantees that each new
audit pass delivers **original** findings instead of re-proposing what is already registered.

Reset on **2026-07-30** for v2. The v1 bank held 517 fingerprints accumulated across 20 daily passes
between 2026-05-06 and 2026-05-26; 184 of those were resolved and 177 were invalidated by the
multi-provider port (which removed the `workflows/` directory, the `workflow-detection` skill, and the
`model:` / `tools:` agent frontmatter keys). The 131 entries below are the findings that were
re-verified against the v2 tree with fresh evidence. The full v1 history remains in git at `c9cb5c2`.

---

## How It Works

1. Each finding gets a short **fingerprint** (kebab-case slug) describing the theme.
2. Before generating a new report, the agent **reads this index** and excludes any fingerprint already
   registered here.
3. After publishing, new fingerprints are **appended** below with a link to their source report.
4. A critical theme may be re-proposed only with a **narrower scope** (e.g.
   `token-efficiency-context-loading` is distinct from `token-efficiency-tool-output`).

> **Rotation:** entries older than 90 days are meant to move to `_index-archive-YYYY-Q.md` via
> `helpers/archive-index.sh`. **That script currently has no trigger** — no hook, no CI job, no
> installer call — so rotation has never run. This is registered below as a HIGH finding
> (`flow-helpers-archive-index-sh-orphan-of-hook-…`) and must be fixed before the bank grows back.

---

## Fingerprint Convention

| Category | Prefix | Example |
|----------|--------|---------|
| Docs out of sync | `docs-sync-*` | `docs-sync-readme-skills-list` |
| Broken / orphaned references | `ref-*` | `ref-agent-creator-location` |
| Flow / workflow improvement | `flow-*` | `flow-bugfix-parallel-marker` |
| Agent improvement | `agent-*` | `agent-setup-assistant-size` |
| Skill improvement | `skill-*` | `skill-security-add-incident-response` |
| Token economy | `token-*` | `token-context-loading-dedup` |
| Automation / scripts / hooks | `auto-*` | `auto-skill-frontmatter-validator` |
| Governance / policy | `gov-*` | `gov-orphan-scan-redundancy` |

---

## Statistics

| Date | Published | Originals (cumulative) | Executed / Reverted |
|------|-----------|------------------------|---------------------|
| 2026-05-06 → 2026-05-26 | 517 across 20 passes | 517 | 181 ✅ · 2 ↩️ · 1 🟢 — [archived in git at `c9cb5c2`] |
| 2026-07-30 | 131 (consolidation, no new findings) | 131 | — |
| 2026-07-31 | — (execution pass, no new findings) | 131 | **120 ✅ · 1 ⚠️ · 10 🔴** — throughput **92%** declarado |
| 2026-07-31 | 11 (guardian audit pass) | 142 | Fase 1: **49 de 121 verificados** → 41 ✅ · 3 🟡 · 5 🔴 (**84% confirmado, 10% reaberto**) · Fase 1b: **0% de mortalidade** (0 de 10) |
| 2026-08-12 | 1 (guardian audit pass) | 143 | Fase 1: **30 de 124 verificados** → 26 ✅ · 2 🟢 · **0 🔴 (0% reaberto)** · Fase 1b: **9% de mortalidade** (1 de 11 🟢) · delta de 187 arquivos |
| 2026-08-12 | 5 (guardian audit pass, 2ª execução) | 148 | Fase 1: **6 verificados** (2 marcações da manhã + 4 alvos no delta) → 3 ✅ · **0 🔴** · Fase 1b: **0% de mortalidade** (0 de 2) · delta de 23 arquivos desde `07e0725` |
| 2026-08-14 | 26 (guardian audit pass) | 174 | Fase 1: **49 de 124 verificados** (todos HIGH/MEDIUM-HIGH + 30% do resto) → 42 ✅ · 4 🟡 · 3 🔴 (**86% confirmado, 6,1% reaberto**) · Fase 1b: **0% de mortalidade** (0 de 25) · delta de 16 arquivos desde `3fbe371` |
| 2026-08-21 | 37 (guardian audit pass) | 211 | Fase 1: **48 de 119 verificados** (todos HIGH/MEDIUM-HIGH + 30% do resto) → 43 ✅ · 3 🟡 · 2 🔴 (**90% confirmado, 4,2% reaberto**) · Fase 1b: **2,4% de mortalidade** (1 de 42 🟢) · delta de 39 arquivos em 33 commits desde `c03f898` |
| 2026-08-28 | 21 (guardian audit pass) | 232 | **Delta zero** — `HEAD` = `a67cac9` = baseline anterior; o output do pass de 2026-08-21 estava não commitado. Fase 1: **22 de 73 não cobertos** (os 18 HIGH/MEDIUM-HIGH já verificados contra este mesmo sha em 2026-08-21) → 18 ✅ · 2 🟡 · 2 🔴 (**82% confirmado, 9,1% reaberto**); acumulado contra `a67cac9`: **70 de 121 (58%)** → 61 ✅ · 5 🟡 · 4 🔴 (**87% / 5,7%**) · Fase 1b: **0% de mortalidade** (0 de 50) — reflete a imobilidade do repositório, não durabilidade do banco |
| 2026-09-04 | 3 (guardian audit pass) | 235 | **Delta zero pelo 3º pass consecutivo** — `HEAD` = `a67cac9` = baseline anterior; o output de 2026-08-21 e 2026-08-28 seguia não commitado (58 fingerprints só no disco). Fase 1: **17 de 51 não cobertos (33%)** → 13 ✅ · 2 🟡 · 2 🔴 (**76% confirmado, 11,8% divergente**); acumulado contra `a67cac9`: **87 de 121 (72%)** → 74 ✅ · 7 🟡 · 6 🔴 (**85% / 6,9%**) · Fase 1b: **0% de mortalidade** (0 de 110; 8 verificados como teste da premissa de árvore imóvel) |
| 2026-09-11 | 4 (guardian audit pass) | 239 | Primeiro delta de baseline em 4 passes, mas **zero de código** — `HEAD` = `9530551`, um commit (`docs(reports): metrics reports updates`) sobre 2 arquivos de métricas; último commit de código `a1e3791`, 21 dias. Fase 1: **12 de 34 não cobertos (35%)** → 9 ✅ · 2 🟡 · 1 🔴 — **0 🔴 nova** (a única 🔴 já estava registrada desde 2026-07-31); acumulado **99 de 121 (82%)** → 83 ✅ · 9 🟡 · 7 🔴 (**84% / 7,1%**) · Fase 1b: **0% de mortalidade** (0 de 113; 6 verificados como teste da premissa) · Eixos A, D e E: nenhum achado original |
| 2026-09-18 | 24 (guardian audit pass) | 263 | Primeiro delta de **código** em 5 passes, e mínimo — `HEAD` = `ef69da3`, 2 arquivos (`scripts/install.sh`, `scripts/new-adr.sh`) num commit de 2026-09-17. Fase 1: **16 de 46 não cobertos (35%)** → 13 ✅ · 1 🟡 · 2 🔴 (**81,3% confirmado, 12,5% reaberto** — maior taxa desde 2026-09-04, abaixo do limiar de 15%); acumulado **115 de 121 (95%)** → 96 ✅ · 10 🟡 · 9 🔴 (**84% / 7,4%**) · Fase 1b: **3,2% de mortalidade** (2 de 63 — 1 🟢 + 1 ⚰️ por premissa refutada) · **4 fingerprints abertos mediram pior que no registro** (`install.sh` 503→1244, `orchestration` 377→391, coding agents 8→9, heredoc 1→3 chaves faltantes) · 67 candidatos descartados por duplicação |
| 2026-10-02 | 21 (guardian audit pass) | 284 | **Maior delta da história do banco** — `HEAD` = `5e338d9`, **650 commits e 728 arquivos** desde `ef69da3`, concentrados em contas/entitlement (ADR-0029), instaladores de CLI (ADR-0028), `infra/` e task board. Fase 1: **68 de 133 verificados (51%)** (todos HIGH/MEDIUM-HIGH + 30% do resto) → 64 ✅ · 4 🟡 · **0 🔴 (94,1% confirmado, 0% reaberto)** — e 25 dos 68 carregavam marca de 24–48 h, todas confirmadas; acumulado **115 de 121 (95%)** do conjunto v2 mais o lote novo de 2026-10-02 · Fase 1b: **97 de 97 (100%)** → **9,3% de mortalidade** (9 🟢, a maior desde a consolidação) · **8 fingerprints abertos mediram pior que no registro** e 2 mudaram de arquivo (re-ancoragem pendente) · Eixo A: **nenhum achado original** (124 hits → 23 candidatos → 0 violações; 17 já abertos) · 56 candidatos descartados por duplicação |
| 2026-10-10 | 3 (guardian audit pass) | 287 | Delta de **62 commits e 183 arquivos** desde `5e338d9`, concentrados em `app/` (52) e `scripts/lib` (23) — subárvores com 1 menção no banco — e **nenhuma marca de execução nova em 8 dias**. Fase 1: **76 de 153 (50%)** (todos HIGH/MEDIUM-HIGH + 30% do resto) → 64 ✅ · 6 🟡 · 6 🔴 (**84,2% confirmado · 1,3% reaberto novo**, 1 de 76; as outras 5 🔴 já estavam reabertas) · Fase 1b: **109 de 109 (100%)** → **1,8% de mortalidade** (2 🟢: o HIGH do `install-cli.sh` por `5dcf340` e o auto-learn pela ADR-0034) · **10 fingerprints abertos mediram pior** e 5 foram re-ancorados · Eixo A: **nenhum achado original** (124 hits → 23 candidatos → 0 violações) · 30 de 33 candidatos descartados |
| 2026-10-17 | 7 (guardian audit pass) | 294 | Delta de **76 commits e 157 arquivos** desde `349f18c` — o maior em `skills/shared` (21) e `commands/` (30) desde a consolidação — com o baseline **re-fixado de `78c11a6` para `bb0e883`** no meio do pass, depois que 46 commits entraram enquanto as Fases 0 e 1 corriam. Fase 1: **71 de 142 (50%)** (todos os 41 HIGH/MEDIUM-HIGH + 30% do resto, `seed=20261017`) → 66 ✅ · 5 🟡 · **0 🔴 (93,0% confirmado, 0% reaberto)** — segundo melhor placar do banco · Fase 1b: **111 de 111 (100%)** → **0% de mortalidade**, e o zero não é imobilidade: **11 alvos abertos foram tocados pelo delta e os 11 seguem reproduzindo** · **5 fingerprints abertos mediram pior** (`interaction-patterns` 209→323 linhas × 34 comandos, `CLAUDE.md` 647→678, `checks-list` 681→715, wiki index 13.715→15.233 B, `project-context` 'git log' 1→0 ocorrências) · Eixo A: **nenhum achado original** (125 hits → 2 candidatos → 0 violações) · 11 candidatos descartados por duplicação · **nota de método:** o campo `alvo:` nomeia o arquivo que descreve o problema, não o corrigido — aplicá-lo como alvo de janela teria dado 8 falsos 🔴 de 71 (11,3%) |

| 2026-10-24 | 2 (guardian audit pass) | 296 | Delta de **98 commits e 704 arquivos** desde `bb0e883` — o segundo maior do banco — com o working tree carregando **79 arquivos modificados e 9 não rastreados** durante todo o pass; toda evidência foi lida de `git show HEAD:<path>` e **2 candidatos morreram na Porta 0** por existirem só no disco (`docs-templates/SKILL.md` 153 linhas no `HEAD` contra 301 no disco). Fase 1: **75 de 152 (49,3%)** (todos os 42 HIGH/MEDIUM-HIGH + 30% do resto, `seed=20261024`) → 61 ✅ · 1 🟢 · 9 🟡 · 4 🔴 (**82,7% confirmado, 0% reaberto novo** — segundo pass consecutivo em zero; as 13 divergências já carregavam anotação) · Fase 1b: **118 de 118 (100%)** → **0,85% de mortalidade** (1 🟢: o parágrafo dos "sete comandos sem agente" saiu do `CLAUDE.md`), e o zero não é imobilidade: **37 alvos abertos foram tocados pelo delta e 36 seguem reproduzindo** · **8 fingerprints abertos mediram pior** (`CLAUDE.md` 426→582, `interaction-patterns` 209→318, `checks-list` 681→791, `fix-patterns` 517→622, `orchestration` 377→402, Jira 11→13 agentes, skills 151→156, descrições de comando divergentes 40 de 40) e 1 re-ancorado (`04-task-board.sh`) · Eixo A: **1 achado original** (127 hits → 14 candidatos → 1 violação) · 21 candidatos descartados por duplicação |

| 2026-11-07 | 19 (guardian audit pass) | 315 | Delta de **154 commits e 880 arquivos** desde `b64428b` — o 3º maior do banco — com a árvore suja (10 modificados + 2 diretórios não rastreados) durante todo o pass; evidência lida de `git show HEAD:<path>`. Fase 1: **75 de 152 (49,3%)** (todos os 42 HIGH/MEDIUM-HIGH + 30% do resto, `seed=20261107`) → 60 ✅ · 12 🟡 · 3 🔴 (**80,0% confirmado, 0% reaberto novo** — 3º pass consecutivo em zero; as 3 🔴 e 5 das 12 🟡 já anotadas) · Fase 1b: **130 de 130 (100%)** → **3,85% de mortalidade** (4 🟢 + 1 ⚰️, a 2ª maior desde a consolidação), e o zero-ish não é imobilidade: **71 dos 130 alvos abertos (55%) foram tocados pelo delta e 66 desses 71 seguem reproduzindo** · **24 fingerprints abertos mediram pior** (triplo do recorde: `interaction-patterns` 209×26→372×45, wiki index 13.715→27.768 B, `CHANGELOG.md` 441→2.463, `session-start.sh` 118→460, `install.sh` 503→1.405, índice de skills 12.751→19.360 chars) · Eixo A: **nenhum achado original** (130 hits → 27 candidatos → 0 violações; 4º zero em 5 passes) · 51 candidatos descartados por duplicação, incluindo **2 pares fundidos cross-eixo** e 2 premissas refutadas por evidência própria · **achado principal: a cópia instalada versionada em `.dev-team-agents/` está 5 dias atrás da fonte (58 de 664 arquivos divergem, 16 sem contrapartida) e é ela que os symlinks de `.claude/` resolvem** |
| 2026-11-14 | 17 (guardian audit pass) | 332 | **Menor delta desde 2026-09-18** — 16 commits e 86 arquivos desde `5133c8c`, concentrados em `skills/third-party` (21), `skills/shared` (12), `app/src` (7), `docs/development` (6) — e **primeiro working tree limpo em três passes**, logo toda evidência vem do disco. Fase 1: **75 de 151 (49,7%)** (todos os 43 HIGH/MEDIUM-HIGH + 30% dos 108 restantes, `seed=20261114`) → 57 ✅ · 13 🟡 · 5 🔴 (**76,0% confirmado, 0% reaberto novo** — 4º pass consecutivo em zero; as 5 🔴 e 11 das 13 🟡 já anotadas) · nota de método aplicada em **53 dos 75** · **3 reversões silenciosas** (`install.sh:24` re-quebrado no mesmo dia por `d454f63`, `backend-test-specialist` `tier:` vs docs, sidecar de update-check) · Fase 1b: **140 de 140 (100%)** → **0,71% de mortalidade** (1 🟢 por `827b1a9`), e o zero-ish não é imobilidade: **36 dos 140 alvos abertos (26%) foram tocados pelo delta e os 36 seguem reproduzindo** · **46 fingerprints abertos mediram pior — recorde do banco** (quase o dobro dos 24 de 2026-11-07, sobre um delta 5× menor): `CHANGELOG.md` 441→2.470, `install.sh` 947→1.405, wiki index 13.715→27.768 B, `interaction-patterns` 209×26→404×44, READMEs 228→501 cada · Eixo A: **nenhum achado original na varredura semente** (130 hits → 49 candidatos → 0 violações; 5º zero em 6 passes) — a única violação do eixo veio da varredura complementar · 98 candidatos descartados de 115, **1 par fundido cross-eixo** (D ↔ E) e **16 premissas refutadas pela evidência própria** · **achado principal: `helpers/archive-index.sh` faz append no arquivo morto antes de reescrever `_index.md`, sem rollback — uma falha no `mv` final deixa 32 slugs duplicados e derruba `check-fingerprint-uniqueness.sh` em todo `Stop`; reproduzido duas vezes durante este pass** |
| 2026-11-21 | 4 (guardian audit pass) | 336 | Delta de **14 commits e 271 arquivos** desde `c6398e5`, mas **190 deles são guias do skill vendorizado** `modern-web-guidance` (`535e04a`): a superfície autoral é de **55 arquivos**, concentrados em `skills/design/seo-optimization` (6), `agents/` (5), `docs/development/adrs` (4) e `docs/development/aeo-geo` (3). Fase 1: **22 de 22 (100%)** — o conjunto verificável (✅ + ⚠️) caiu a 22 entradas e dispensou amostragem — → 16 ✅ · 5 🟡 · 1 🔴 (**72,7% confirmado, 4,5% reaberto novo**: **quebra quatro passes consecutivos em 0%**); nota de método de 2026-10-17 aplicada aos **22** (sem ela, `spec-gate` daria 🔴 falso) · **3 divergências novas** (1 🔴 + 2 🟡), as outras 3 🟡 reconfirmadas · Fase 1b: **123 de 123 (100%)** → **0% de mortalidade**, e o zero não é imobilidade: **19 dos 123 alvos (15%) foram tocados pelo delta e os 19 seguem reproduzindo**, 10 re-ancorados · **8 fingerprints abertos mediram pior** (`description` divergente 35→43 de 43, `warn-once` 3→5 consumidores, `hooks/lib/` 10→14 arquivos, tabela de comandos dos READMEs 34/35→41/43 com 2ª ausência, `CLAUDE.md` 602 linhas cruzando o aviso de 600, `product-analyst` e `frontend-developer` em exatamente 211 = o cap) · Eixo A: **nenhum achado original** (130 hits → 14 candidatos → 0 violações; 6º zero em 7 passes) · Eixo C: **nenhum achado original**, 5 premissas refutadas · 9 de 13 candidatos descartados por duplicação e **12 premissas refutadas pela evidência própria** · **achado principal: a marca 🟢 de 2026-10-24 em `flow-claude-md-no-agent-command-list-says-seven-omits-push-and-merge` registrou a saída do parágrafo do `CLAUDE.md`, não sua correção — `309bebc` o moveu para `CLAUDE-md/commands.md:65`, que *ships* enquanto `CLAUDE.md` é removido pelo `KEEP_ROOT` de `install.sh:400`, e ele segue dizendo "All seven" contra os nove de `commands.json`; reclassificada 🔴** |
| 2026-11-28 | 3 (guardian audit pass) | 339 | Delta de **65 commits e 130 arquivos** desde `17bfb26` — o 4º maior dos últimos seis passes — com a árvore suja (58 modificados + 9 não rastreados, 1.555 inserções fora do `HEAD`) durante todo o pass; evidência lida de `git show HEAD:<path>`. **O conjunto verificável (✅ + ⚠️) caiu de 22 para 7** porque `e2acb36` e a rotação não commitada da seção de 2026-08-28 levaram as marcas ✅ para `_index-archive-2026-Q3.md`, que a Fase 0 não lê — a rotação apaga a memória de verificação do Modo Guardião. Fase 1: **7 de 7 (100%)**, sem amostragem → 4 ✅ · 3 🟡 · **0 🔴 (57,1% confirmado, 0% reaberto novo** — volta a zero depois dos 4,5% de 2026-11-21; os 57,1% são o pior placar do banco por aritmética, não por qualidade: a rotação deixou no conjunto justamente os 3 já anotados 🟡) · nota de método de 2026-10-17 aplicada aos 7 · Fase 1b: **93 de 93 (100%)** → **0% de mortalidade** (0 🟢, 0 ⚰️; 76 de 76 alvos existem no `HEAD`), e o zero não é imobilidade: **22 dos 93 alvos abertos (24%) foram tocados pelo delta e os 22 seguem reproduzindo** · **4 fingerprints abertos mediram diferente** (wiki index 27.768→**29.148 B**, 2,1× o registro; rota do `orchestrator` 10 de 42→**10 de 47**; `canonical-facts` 285→281; e o pai do achado do Eixo E mediu **melhor**: 0 de 34→8 de 47 comandos citando `orchestration`) · Eixo A: **nenhum achado original** (129 hits → 13 candidatos → 0 violações; **7º zero em 8 passes**), e a varredura complementar nos 5 comandos novos deu 0 hits · Eixo B: **nenhum achado original** (174 de 174 referências de skill resolvem; 4 helpers limpos) · 15 de 18 candidatos descartados por duplicação e **7 premissas refutadas pela evidência própria** · **achado principal: a rotação do índice remove marcas ✅ do alcance do Modo Guardião antes de qualquer verificação — e a marca 🔴 que descreve o helper (`docs/reports/_index.md:23-26`, "no trigger … rotation has never run") ficou duplamente falsa, porque a rotação rodou em `e2acb36`** |
| 2026-12-05 | 1 (guardian audit pass) | 340 | **Maior delta da história do banco por contagem de arquivos** — `HEAD` = `94e3261`, **613 commits e 1.349 arquivos** desde `efcce59` (recordes anteriores: 880 em 2026-11-07, 728 em 2026-10-02), concentrados em `.dev-team-agents/skills` (329), `app/src` (256), `app/test` (126) e `.dev-team-agents/scripts` (96); **árvore rastreada limpa** pela 1ª vez em três passes, logo evidência do disco. Fase 1: **7 de 7 (100%)**, sem amostragem → 5 ✅ · 2 🟡 · **0 🔴 (71,4% confirmado, 0% reaberto novo** — 3º pass consecutivo em zero; os 71,4% são aritmética da rotação, não qualidade: 3 das 7 chegaram anotadas 🟡), nota de método de 2026-10-17 aplicada às 7, e **1 das 3 🟡 herdadas fechou** (`install.sh:24` `BASH_SOURCE` sem `:-`, por `0c20259` dentro deste delta) · Fase 1b: **94 de 94 (100%)** → **1,06% de mortalidade** (1 ⚰️ por `bd959c6`/ADR-0075, 0 🟢), e o zero de 🟢 não é imobilidade: **47 dos 94 alvos abertos (50%) foram tocados pelo delta e os 47 seguem reproduzindo** · **11 fingerprints abertos mediram pior**, dois em ordem de grandeza (wiki index 13.715 → **48.335 B**, 3,52×; cópia instalada 58/664 → **290 divergências** e **150 arquivos de `scripts/` sem contrapartida**) e 5 re-ancorados · Eixo A: **nenhum achado original** (131 hits → 6 candidatos → 0 violações; **8º zero em 9 passes**), com a medição de que **15 dos 131 hits são ruído lexical** · Eixos B, D e E: **nenhum achado original** · 8 candidatos descartados, **1 par fundido cross-eixo** (E → C) e **11 premissas refutadas pela evidência própria** · **achado principal: a Fase 0 lê o preâmbulo por offset fixo (`sed -n '1,120p'`) e a legenda de status termina exatamente em `:120` — a linha desta tabela a empurra para fora, e as primeiras definições a sair são as dos conjuntos de exclusão e verificável** |


**v1 → v2 triage:** 334 candidates verified against `HEAD` = `7f85ed7` · 157 survived · 177 died
(53% mortality) · 26 merged as cross-axis duplicates → **131 registered**.

Severity at registration: 11 HIGH · 7 MEDIUM-HIGH · 44 MEDIUM · 42 LOW-MEDIUM · 27 LOW.
**All 11 HIGH are ✅ Executed.**

### The 10 that remain open

Each was verified against the tree on 2026-07-31 and is annotated inline below with why it is
still open. They cluster into three groups:

| Group | Findings | Why they were not closed |
|---|---|---|
| Script decomposition | `install.sh` (now 947 lines), `session-start.sh` (174) | Both grew rather than shrank. Real work, no blocker — simply not reached in this pass. |
| Unadopted patterns | skills `scripts/` subdir, `commit-msg`/Husky registration, 3 unregistered hook events, repo dogfooding only `Stop`, `adr` skill reachable from 1 agent, README `@section` anchors | Each proposes adopting a mechanism the repo does not use anywhere yet. That is a design decision, not a repair. |
| No measurement | CHANGELOG rotation, token-efficiency metric | Both need a threshold or metric nobody has defined. |

The one ⚠️ Partial is the malformed git tags: a CI gate now blocks new ones, and the two published
tags were deliberately left in place because deleting a published tag breaks anyone pinned to it.

> **Instruction for the research agent:** when reading this index, **exclude from generation**:
> - every fingerprint marked ✅ **Executed** — already implemented;
> - every fingerprint marked ↩️ **Reverted** — implemented then deliberately removed;
> - every fingerprint marked 🟢 **Resolved** — resolved by a related change.
>
> ⚠️ **Partial** fingerprints may be re-proposed with a **narrower scope** covering only the pending
> sub-scope described in the note.
>
> **Guardian mode (optional):** when verifying ✅ Executed marks, cross-check against
> `git log --since="<mark-date>"` to detect same-day reverts.

---

## Registered Fingerprints

<!--
  Line format:
    - `<fingerprint>` — **SEVERITY** — description — [report](path) [— ✅ **Executed:** YYYY-MM-DD]

  Status legend:
    ✅ Executed    — implemented; do not re-propose
    ⚠️ Partial     — partially addressed; re-propose only the pending sub-scope
    ↩️ Reverted    — implemented then deliberately reverted; do not re-propose
    🟢 Resolved    — resolved by a related change
    (no marker)   — registered, not yet implemented

  All 131 entries below are unmarked: they were re-verified as reproducing at HEAD 7f85ed7.
-->

## 2026-09-11 — Auditoria guardiã (verificação + 5 eixos)

Baseline `9530551` · baseline anterior `a67cac9` · delta de **1 commit / 2 arquivos, nenhum de
código** (último commit de código: `a1e3791`, 21 dias). Fase 1: **12 de 34 não cobertos (35%)** →
9 ✅ · 2 🟡 · 1 🔴 (a 🔴 já registrada desde 2026-07-31; **0 🔴 nova**); acumulado **99 de 121 (82%)**
→ 83 ✅ · 9 🟡 · 7 🔴. Fase 1b: **0% de mortalidade** (0 de 113). Eixos A, D e E: nenhum achado
original — ver os relatórios para as medições que sustentam o zero.

### Referências e Consistência (`docs-sync-*`) — 2

- `docs-sync-telemetry-fresh-install-default-documented-true-while-install-sh-writes-false-without-consent` — **HIGH** — alvo: `CLAUDE.md` — `:386` e `skills/shared/user-preferences/SKILL.md:50,66` dizem que `telemetry` nasce `true` em arquivo novo; `scripts/install.sh:1057` define `TELEMETRY_VALUE="false"` e `:1117` sobrescreve o valor do schema antes de serializar — os outros dois espelhos (`CLAUDE-md/preferences.md:51`, `README.md:277`) já dizem o correto; é texto residual do comportamento anterior a `2e12335` — [report](2026-09-11/02-referencias-e-consistencia.md) — 📍 **Re-ancorado em 2026-10-10:** `CLAUDE.md:370` e `scripts/install.sh:1181` (`TELEMETRY_VALUE="false"`); a contradição persiste no caminho não-interativo (`curl … | bash`), onde `:1215` registra "No terminal available … so it is DISABLED" — 📍 **Re-ancorado em 2026-12-05:** `CLAUDE.md:318` ("all default to `true` in a fresh file"), `scripts/install.sh:1300` (`TELEMETRY_VALUE="false"`) e `:1327` no caminho não-interativo; `skills/shared/user-preferences/SKILL.md:64,99` seguem documentando `true`. A contradição reproduz
- `docs-sync-reports-index-preamble-declares-archive-index-trigger-less-while-stop-99b-dispatches-it` — **MEDIUM-HIGH** — alvo: `docs/reports/_index.md` — `:23-26` afirma que `helpers/archive-index.sh` "currently has no trigger — no hook, no CI job, no installer call"; `scripts/hooks/stop/99b-archive-index.sh` existe desde `cc28900` e casa o `SUBSCRIPT_RE` de `stop.sh:57`, e o fingerprint citado no próprio aviso está ✅ Executed em `:144` — o bloco está dentro das linhas 1-120 que a Fase 0 lê antes de qualquer outra coisa — [report](2026-09-11/02-referencias-e-consistencia.md) — 🔴 **Reaberto na verificação de 2026-10-10:** nenhum commit da janela de 2026-09-11 tocou `docs/reports/_index.md` (os commits em volta são `3acaa89` de 2026-09-12 e `6b3846f` de 2026-09-18, ambos "add guardian audit pass"), e no `HEAD` `_index.md:23-26` segue afirmando "That script currently has no trigger — no hook, no CI job, no installer call — so rotation has never run" contra `scripts/hooks/stop/99b-archive-index.sh:21`, que dispara `helpers/archive-index.sh` com stamp diário — 🔴 **Reconfirmado e agravado na verificação de 2026-11-28:** as duas metades da afirmação de `:23-26` são falsas no `HEAD` — além de `scripts/hooks/stop/99b-archive-index.sh` disparar o helper, **a rotação rodou**: `e2acb36` (2026-11-24) moveu a seção de 2026-08-21 para `_index-archive-2026-Q3.md` e a da seção de 2026-08-28 estava no disco durante o pass, contra "so rotation has never run"

### Fluxos, Comandos e Automação (`auto-*`) — 2

- `auto-no-gate-validates-claude-md-file-structure-tree-against-real-tree-four-recurrences-each-discarded-as-duplicate` — **MEDIUM-HIGH** — alvo: `helpers/` — `grep -rli "file structure" helpers/*.sh .github/scripts/ci/*.sh scripts/hooks/stop/*.sh` devolve zero; quatro divergências em seis semanas (`docs/prompts/` 08-14 · 3 de 5 templates 08-21 · `docs/harness.md` 08-28 · `hooks/lib/agent-usage.sh` hoje), cada uma corretamente descartada pela Porta 3 contra `ref-claude-md-file-structure-*`, o que torna a classe estruturalmente invisível ao banco — `CLAUDE.md:344-347` fecha `hooks/lib/` com `└──` em três arquivos e há quatro — [report](2026-09-11/03-fluxos-e-comandos.md)
- `auto-check-fingerprint-uniqueness-grep-admits-discarded-candidate-lines-as-slugs-inflating-count-and-silent-sed-fallthrough` — **MEDIUM** — alvo: `helpers/check-fingerprint-uniqueness.sh` — `:35` casa qualquer `^- \`[a-z]`, inclusive linhas da seção `### Descartados por duplicação` (`_index.md:311`, `:343`), e o `sed` de `:36` não casa nelas e as repassa **inalteradas**, promovendo prosa a chave de unicidade; o gate reporta 237 onde há 235 vivos, e dois descartes com a mesma redação disparariam falha bloqueante no CI e no `Stop` — mesmo defeito no comando da Fase 0 em `_prompt-auditoria.md:44` — [report](2026-09-11/03-fluxos-e-comandos.md)

### Descartados por duplicação

**Porta 5 (estado — já registrado e aberto), 34:** os 22 candidatos genuínos do Eixo A
(`frontend-developer.md:3,72,91,96,134-139` · `frontend-test-specialist.md:141-153` ·
`database-specialist.md:66-73,84,133` · `devops-specialist.md:46-56,137-148` ·
`security-specialist.md:80-85` e § Tooling SAST · `backend-reviewer.md:30` ·
`frontend-reviewer.md:112,114` · `mobile-developer.md:159` e description ·
`setup-assistant.md:146-147` · `commit.md:125-133` · `audit.md:54,126,128` · `relayout.md:32` ·
`mobile.md:19,26,27` · `devops.md:2,14`) · `SKILL_DESC_STRICT` false vs. true · teto 205 vs. 211 ·
lista de oito coding agents vs. nove · README sem `/devteam:install` · par `metrics-last-20-days`
fora do gate de sync · output de três passes fora do remoto · bloco de commit "two report files" ·
Plan Gate insatisfazível · `commands/commit.md:144-147` · `seo-specialist` fora do contrato ·
três agentes em 211 linhas · `spec-gate` inalcançável · `migration-v1-to-v2` 438×1 ·
`orchestration` 391 · `interaction-patterns` 209×34 · `token-efficiency` 160×18 · `CLAUDE.md` 602.

**Porta 3 (semântica — 2 ou 3 de 3 atributos), 6:** `CLAUDE.md:344-347` omitindo
`hooks/lib/agent-usage.sh` (**3 de 3** contra a família `ref-claude-md-file-structure-*`; a lacuna
de *gate* virou achado próprio acima) · `product-analyst.md:128-153` restatando a cascata de
worktree (2 de 3 contra `token-worktree-isolation-block-7-lines-x-8-agents`) · `CLAUDE-md/*.md` sem
teto em `size-limits.sh` (2 de 3 contra `token-claude-md-426-lines-still-monolithic-…`) · os quatro
docs de instalação sem menção a telemetria/`PRIVACY.md` (2 de 3 contra o achado HIGH deste pass) ·
`docs/prompts/` e `docs/reports/` como dois lares para prompts (2 de 3) · as 3 cargas duplicadas do
`orphan-skill-scan` (falsos positivos do scanner, verificados em 2026-08-21).

**Porta 4 (escopo menor sem sub-escopo novo), 2:** `output-format` 203 × 9 sítios (terceira
rejeição por esta porta; o único sub-escopo já é `token-output-format-third-copy-of-plan-format-…`)
· `preferences.json` lido inteiro em 31 sítios.

**Hipóteses refutadas por evidência, 5:** `99b-archive-index.sh` "ignora o fast-path do
dispatcher" (cabeçalho `:11-12` justifica: gate temporal com stamp diário em `:26-30`) ·
`software-architect` "carrega 29 skills incondicionalmente" (24 sob `**Conditional skill loads**`,
`:31-56`) · `comments-policy` "duplicada em 15 agentes" (15 formulações distintas por papel) ·
Foundational Rule "idêntica nos três reviewers" (é a linha única de delegação prescrita) ·
`/devteam:seo` "declarado mas não disparado" (honrado em `frontend.md:21`, `fullstack.md:21-22`,
`spawn-classifier:38-39`).

**Verificados como corretos, 3:** `commands.json` × tabela do `CLAUDE.md` × `commands/` (35=35=35) ·
`tiers.json` `agent_effort` × os cinco especialistas do `CLAUDE.md` · resolução de todas as
referências de template.

**Falsos positivos por substring no Eixo A: 25 de 124 (20,2%)** — o regex semente de
`_prompt-auditoria.md:143-146` não usa fronteira de palavra: `pip`×13 (em *pipeline*), `express`×3,
`rspec`×2 (*perspective*), `react`×2 (*reactivation*), `postgres`×2, `docker`×2, `aws`×2, `php`,
`golang`, `nest` (*nested*). Proporção muito acima dos 3 de 124 reportados em 2026-09-04, que
contava apenas as linhas inspecionadas manualmente.

---

## 2026-09-18 — Auditoria guardiã (verificação + 5 eixos)

Baseline `ef69da3`, baseline anterior `9530551`. Delta de código de **2 arquivos**. Fase 1: 16
verificados → 13 ✅ · 1 🟡 · 2 🔴. Fase 1b: 63 de 117, mortalidade 3,2%. **24 achados originais**, 67
candidatos descartados pelo Protocolo Anti-Duplicação. Ver [o relatório do pass](2026-09-18/index.md).

### Agnosticismo de Stack (`agent-*`) — 4

- `agent-mobile-developer-routing-rules-restates-five-runner-matrix` — **MEDIUM-HIGH** — alvo: `agents/mobile-developer.md` — `:149` (§ Routing Rules) congela uma matriz de 5 runners (`jest`, `vitest`, `flutter test`, `xcodebuild test`, `./gradlew test`) que `scoped-test-execution` § Runner Filters resolve em 11 com filtros de escopo e override por script do projeto; contradiz `:171`, que manda derivar da skill — [report](2026-09-18/01-agnosticismo-de-stack.md)
- `agent-tracker-monoculture-jira-in-eleven-bodies-linear-reachable-from-one` — **MEDIUM** — alvo: `agents/` — 11 agentes têm `## Jira Integration` e 6 prescrevem o padrão de branch do Jira em seção de comportamento, enquanto `skills/integrations/linear/SKILL.md` só é alcançável de `product-analyst.md:177`; `orphan-skill-scan` não reporta porque a referência única satisfaz o check — [report](2026-09-18/01-agnosticismo-de-stack.md) — **Refina:** `agent-jira-detection-branch-naming-block-duplicated-no-canonical-home`
- `agent-seo-specialist-foundational-rule-names-next-seo-astro-seo` — **LOW-MEDIUM** — alvo: `agents/seo-specialist.md` — `:27` (§ Foundational Rule) ilustra "o que o framework já provê" apenas com `next-seo` e `astro-seo`, na linha que decide se uma dependência nova será proposta, num agente auto-spawnado também em stacks server-rendered — [report](2026-09-18/01-agnosticismo-de-stack.md)
- `agent-code-reviewer-output-template-pins-file-js-six-placeholders` — **LOW** — alvo: `agents/code-reviewer.md` — `:144,148,153,157,160,163` (§ Review Output Format) usam `file.js` nos seis placeholders, inclusive no caminho `Review type: Backend`, enquanto `backend-reviewer.md:166-186` roda `.go/.php/.py/.rb/.ts` de propósito — [report](2026-09-18/01-agnosticismo-de-stack.md)

### Referências e Consistência (`ref-*`, `docs-sync-*`, `auto-*`) — 5

- `ref-comments-policy-routing-table-points-to-sections-dir-not-references` — **MEDIUM-HIGH** — alvo: `skills/shared/comments-policy/SKILL.md` — `:107-109` roteiam para `sections/type-annotations.md`, `sections/aaa-pattern.md` e `sections/anti-patterns.md`; os três vivem em `references/` e `sections/` contém outros arquivos — a tabela que `CLAUDE.md:161` declara canônica tem 3 caminhos mortos, em skill carregada por 8+ agentes — [report](2026-09-18/02-referencias-e-consistencia.md) — ✅ **Executed:** 2026-10-02
- `docs-sync-preferences-mirror-registry-names-readmes-omits-docs-pair` — **MEDIUM-HIGH** — alvo: `CLAUDE.md` — `:382` lista `README.md`/`README.pt-BR.md` como espelhos de `preferences-defaults.json`, mas a tabela migrou em `affc6fe` para `docs/user-preferences{,.pt-BR}.md`, que não constam do registro e já perderam `auto_learn_before_commit` nos dois idiomas — [report](2026-09-18/02-referencias-e-consistencia.md) — ✅ **Executed:** 2026-10-02
- `auto-orphan-skill-scan-user-invocable-parser-overruns-into-next-table` — **MEDIUM** — alvo: `helpers/orphan-skill-scan.sh` — o `awk` de `:37` termina em `/^### /`, que não casa `#### User-Invocable Commands`, então a janela vai de `CLAUDE.md:189` a `:266` e captura 5 nomes em vez de 3 — `current-context` e `spawn-classifier` ficam isentas da detecção de órfãos — [report](2026-09-18/02-referencias-e-consistencia.md)
- `ref-monitoring-loki-config-reference-unreachable-no-gate-covers-references-dir` — **LOW-MEDIUM** — alvo: `skills/devops/monitoring/references/loki-config.md` — `rg -n 'loki-config' .` devolve só o próprio arquivo (83 linhas shipadas); `orphan-skill-scan.sh:122-123` pula `references/` por construção, `orphan-template-scan` só cobre `templates/` e `size-limits.sh` isenta o diretório — reachability de `references/` não tem gate algum — [report](2026-09-18/02-referencias-e-consistencia.md)
- `docs-sync-providers-md-zen-premium-column-mixes-namespaces-pinned-ids` — **LOW-MEDIUM** — alvo: `docs/providers.md` — `:215-218` sugerem `opencode/claude-opus-4-7`, `opencode/gpt-5.6-terra` e `opencode/gpt-5.6-luna`: ids Codex com prefixo trocado, mais o id pinado que `:51` declara aposentado, num documento que convida à substituição em `tiers.json` — [report](2026-09-18/02-referencias-e-consistencia.md)

### Fluxos, Comandos e Automação (`auto-*`, `flow-*`) — 5

- `auto-stop-03c-reuse-lint-gates-on-csv-registry-while-harness-writes-md` — **HIGH** — alvo: `scripts/hooks/stop/03c-reuse-lint.sh` — `:11` testa `docs/development/reuse-guidelines.csv` e `:12` sai 0 quando ausente; o registro que `/devteam:rule` escreve e `reuse-lint.sh:15` lê é `.md` — o único gate automático do sistema de reuse-guidelines nunca rodou em nenhum projeto instalado — [report](2026-09-18/03-fluxos-e-comandos.md) — ✅ **Executed:** 2026-10-02
- `flow-path-rewrites-move-docs-development-but-shipped-scripts-hardcode-it` — **HIGH** — alvo: `scripts/lib/tool-map.json` — `path_rewrites` reescreve `docs/development/` → `docs/` em opencode e Codex, mas `new-adr.sh:14`, `reuse-lint.sh:15` e `03e-adr-gap-check.sh:21` codificam o caminho antigo; o *Check Before Creating* de `/devteam:adr` varre um diretório que o script que ele invoca nunca popula — [report](2026-09-18/03-fluxos-e-comandos.md) — ✅ **Executed:** 2026-10-02
- `auto-install-sh-bash-source-fallback-resolves-to-cwd-and-sources-project-lib` — **MEDIUM-HIGH** — alvo: `scripts/install.sh` — `:51` usa `${BASH_SOURCE[0]:-$0}`; sob `curl … | bash`, `$0` é `bash`, `dirname` devolve `.` e `:54` dá `source` num `lib/state.sh` do projeto do usuário, sobrescrevendo `state_get`/`state_set` — reproduzido; `ef69da3` trocou um erro barulhento por um caminho silencioso — [report](2026-09-18/03-fluxos-e-comandos.md) — ✅ **Executed:** 2026-10-02 — 🟡 **Parcial na verificação de 2026-11-07:** o fallback nomeado está sanado em `scripts/install.sh:63-66`, mas `:24` (`_dta_py="$(dirname "${BASH_SOURCE[0]}")/lib/python.sh"`) reintroduziu o padrão sem guarda — sob `curl … | bash` e `set -euo pipefail` (`:21`) aborta com `BASH_SOURCE[0]: unbound variable`, reproduzido — 🟡 **Reconfirmado em 2026-11-28:** `scripts/install.sh:24` segue sendo `_dta_py="$(dirname "${BASH_SOURCE[0]}")/lib/python.sh"`, sem `:-`, três linhas depois de `set -euo pipefail` (`:21`); o arquivo passou de 947 para **1.405 linhas** — ✅ **Fechado na verificação de 2026-12-05:** `grep -n '_dta_py' scripts/install.sh` sai vazio e todo uso restante de `BASH_SOURCE` é guardado (`:68`, `if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]`), com a armadilha documentada em `:52-54`; fechado por `0c20259` (2026-11-28), dentro do delta deste pass. O arquivo segue crescendo (**1.498 linhas**), o bug nomeado não
- `auto-ci-never-executes-install-sh-nor-new-adr-sh-only-shellcheck-gate` — **MEDIUM** — alvo: `.github/workflows/ci.yml` — nenhum script shipped é executado sob sua invocação documentada (`40-install-fixture.sh:19-21` pula Claude; `new-adr.sh` só aparece na `SLIM_KEEP_LIST`); os dois bugs de runtime de `ef69da3` passam limpos por `bash -n` e por shellcheck — [report](2026-09-18/03-fluxos-e-comandos.md) — ✅ **Executed:** 2026-10-02 — 🟡 **Parcial na verificação de 2026-11-21:** `new-adr.sh` passou a ser executado sob sua invocação documentada (`tests/test_audit_report_fixes.py:55`, `tests/test_index_lint.py:268`, via `03-python.sh`) e os instaladores delegados rodam em fixture, mas `scripts/install.sh` (1.405 linhas) segue sem execução nenhuma — `.github/scripts/ci/provider/40-install-fixture.sh:19-21` ainda pula Claude verbatim e esse arquivo não foi tocado por commit algum da janela de 2026-10-02 (último toque `0d896b7`, 2026-09-30); nos testes o script só é lido como texto (`tests/test_installer_gate.py:186`) — 🟡 **Reconfirmado em 2026-11-28:** `.github/scripts/ci/provider/40-install-fixture.sh:19-21` segue pulando Claude verbatim, e as 15 referências a `install.sh` em `tests/` e `.github/` são leitura de texto ou helper de fixture (`_install_sh_project`) — nunca `bash scripts/install.sh` — 🟡 **Parcial, com avanço material, na verificação de 2026-12-05:** `scripts/install.sh` **passou a ser executado de verdade** — `tests/test_bound_project_update_guard.py:145-146` roda `subprocess.run(["bash", str(INSTALL_SH)], cwd=str(cwd), env=self.env, …)` e `:283-296` monta deliberadamente o cenário `curl … | bash` com um `lib/` gravável por todos, sob `.github/scripts/ci/03-python.sh:25` (`python3 -m unittest discover -s tests -t tests`); entrou por `309d3e7` (2026-11-28), **fora da janela de marcação**, daí 🟡 e não ✅. Resta exatamente a invocação documentada do provider **Claude**: `.github/scripts/ci/provider/40-install-fixture.sh:18-21` segue pulando verbatim (`echo "claude fixture install: skipped …"; exit 0`), sem toque desde `0d896b7` (2026-09-30)
- `auto-99b-archive-index-writes-daily-stamp-even-when-rotation-failed` — **LOW-MEDIUM** — alvo: `scripts/hooks/stop/99b-archive-index.sh` — `:44` faz `|| OUTPUT=""` (destrói exit code e stderr) e `:46-47` gravam o carimbo do dia incondicionalmente; uma rotação quebrada fica indistinguível de uma sem trabalho e o gate diário de `:33` bloqueia nova tentativa por 24 h — [report](2026-09-18/03-fluxos-e-comandos.md)

### Agentes e Skills (`agent-*`, `skill-*`) — 6

- `agent-project-context-delegation-claims-recent-git-log-absent-from-skill-18x` — **HIGH** — alvo: `skills/shared/project-context/SKILL.md` — `grep -c 'recent git log' agents/*.md` → 18 de 18 afirmam que a skill cobre histórico git; `grep -i 'git log'` na skill sai 1 e a § Context Loading Order tem 11 itens, nenhum de histórico — nenhum agente lê o que a árvore mudou, e nenhum tem motivo para suprir a lacuna — [report](2026-09-18/04-agentes-e-skills.md) — 📊 **Mediu pior em 2026-12-05:** **19 de 19** agentes afirmam que a skill cobre histórico git (eram 18 de 18) e `grep -ic "git log" skills/shared/project-context/SKILL.md` saiu de 1 para **0** — a lacuna é total
- `agent-three-reviewers-review-output-template-triplicated-comments-slot-lost` — **MEDIUM-HIGH** — alvo: `agents/code-reviewer.md` — os três reviewers delegam a `pr-review` e em seguida inlinam ~30 linhas de template cada; já divergiu: só o router tem `### Comments` (`:155`) e só os especialistas têm `### SonarQube` — os dois agentes que de fato executam o review não têm onde reportar violação de `comments-policy` — [report](2026-09-18/04-agentes-e-skills.md)
- `skill-git-workflow-type-prefixes-vs-worktree-context-title-branch-naming` — **MEDIUM-HIGH** — alvo: `skills/shared/git-workflow/SKILL.md` — `:24-33` prescreve `feature/*`,`fix/*`,`hotfix/*` (prefixo de tipo) e `worktree/SKILL.md:59-67` prescreve `<context>/<brief-title>`; nenhuma menciona a outra, `CLAUDE.md` reforça a segunda, e a colisão já vazou para `branch-flow.md:198-199`, com `chore`/`fix` na coluna Domain — [report](2026-09-18/04-agentes-e-skills.md)
- `skill-three-security-skills-hold-divergent-ecosystem-scanner-tables` — **MEDIUM** — alvo: `skills/security/dependency-audit/SKILL.md` — a tabela ecossistema→scanner existe em três skills que `security-specialist.md:46,47,50` pode carregar na mesma tarefa, já divergentes (PHP presente em duas, ausente na terceira; Trivy em três formas); num projeto PHP, a ordem de leitura decide se `composer audit` roda — [report](2026-09-18/04-agentes-e-skills.md)
- `skill-test-strategy-inlines-test-pyramid-section-both-loaded-together` — **MEDIUM** — alvo: `skills/testing/test-strategy/SKILL.md` — `:20-55` (36 linhas) duplicam a skill `test-pyramid`, carregada na mesma frase por ambos os test-specialists; os critérios já não batem (`:44` autoriza banco real para integração contra a Hard rule que 5 agentes citam como `[BLOCKING]`) — [report](2026-09-18/04-agentes-e-skills.md)
- `skill-design-system-md-two-divergent-schemas-docs-sync-vs-design-system-audit` — **LOW-MEDIUM** — alvo: `skills/design/design-system-audit/SKILL.md` — `:104` aponta para o esquema canônico de `docs-sync:86-92` (5 seções, com `<!-- last-updated -->`) e `:108-135` emite um concorrente de 7 seções sem o marcador, com três nomes divergentes — a skill precisa de uma linha de prosa para desautorizar o próprio conteúdo — [report](2026-09-18/04-agentes-e-skills.md)

### Economia de Tokens (`token-*`) — 4

- `token-151-skills-flat-symlinked-into-claude-skills-index-12751-chars-per-context` — **MEDIUM-HIGH** — alvo: `scripts/install.sh` — `:599-610` symlinkam 151 das 152 skills para `.claude/skills/`, colocando 12.751 chars (~3.187 tokens) de `name:`+`description:` no índice sempre carregado de **cada** contexto; um `/devteam:fullstack` paga ~22.300 tokens só de índice, enquanto as 483 cargas reais são por caminho explícito — [report](2026-09-18/05-economia-tokens.md) — 📍 **Re-medido em 2026-10-10:** **155** skills (151 de 152 no registro)
- `token-current-context-cache-block-36-of-105-lines-fails-own-scope-rule` — **MEDIUM** — alvo: `skills/shared/current-context/SKILL.md` — `:58-93` (34% do arquivo, ~420 tokens) são implementação bash de um cache carregado por 29 de 35 comandos; no hit (`:81`) o payload não traz as duas listas de arquivos que `:17-18,:23` exigem para a Scope Rule, e o TTL diverge do espelho em `CLAUDE-md/user-data.md:17` — [report](2026-09-18/05-economia-tokens.md)
- `token-graphify-setup-os-detection-30-lines-diverges-from-tool-installers` — **MEDIUM** — alvo: `skills/devops/graphify-setup/SKILL.md` — `:24-53` duplicam a detecção de SO num passo que `:64` já delega a `/devteam:install`, e a cópia divergiu na direção destrutiva: barra o usuário Windows com `winget` que `tool-installers/SKILL.md:12` atende nativamente — [report](2026-09-18/05-economia-tokens.md) — ⚰️ **Obsoleto:** 2026-12-05 — `skills/devops/graphify-setup/SKILL.md` não existe no `HEAD`: `bd959c6` (2026-11-29, "refactor!: remove the graphify plugin") removeu a skill e o plugin, decisão em ADR-0075. Alvo morto por remoção deliberada, não por correção
- `token-telemetry-consent-guard-reforks-python3-above-the-fast-path` — **MEDIUM** — alvo: `scripts/hooks/stop/05-telemetry.sh` — `:31` roda `_telemetry_enabled` (1 fork de `python3`, 8 ms medidos) **acima** do fast-path de `:39` que existe para evitar forks; com K agentes o Stop paga 3+K forks do mesmo veredito imutável, e no default (telemetria `false`) todos são desperdício — [report](2026-09-18/05-economia-tokens.md)

- `auto-github-actions-pinned-to-mutable-major-tags` — **MEDIUM** — alvo: `.github/workflows/ci.yml`, `.github/workflows/release.yml` — todos os 16 `uses:` apontam para tags major mutáveis (`actions/checkout@v4` ×8, `actions/setup-python@v5` ×4, `setup-node`, `upload-artifact`, `download-artifact`, e `ruby/setup-ruby@v1` — o único terceiro); quem controla a tag controla o que roda no CI. Recomendação: fixar `ruby/setup-ruby@v1` em SHA (terceiro, e `release.yml` é o workflow privilegiado) e deixar `actions/*` na tag major até existir config Dependabot para `github-actions`, sem a qual fixar tudo troca um risco pequeno por patches de segurança que ninguém aplica — [report](2026-09-29/00-security-scanners.md) — ✅ **Executed:** 2026-10-02 — 🟡 **Parcial na verificação de 2026-11-21:** `2cdec4d`/`a4957f0` fixaram 27 `uses:` a SHA de 40 caracteres (checkout ×11, upload-artifact ×6, download-artifact ×6, setup-ruby ×3, setup-cli, setup-deno), mas **17 seguem em tag major mutável** — `actions/checkout@v4` ×9, `actions/setup-python@v5` ×5, `actions/setup-node@v4` ×3, dois destes com a dívida por escrito (`# not SHA-pinned: … pin after verifying the SHA`) — 🟡 **Reconfirmado em 2026-11-28:** 52 `uses:`, 32 em SHA de 40 caracteres, 3 workflows reutilizáveis locais → **17 ações de terceiros em tag major mutável**, número idêntico ao de 2026-11-21: `actions/checkout@v4` ×9, `actions/setup-python@v5` ×5, `actions/setup-node@v4` ×3 — 🟡 **Reconfirmado em 2026-12-05, e a condição da própria recomendação venceu:** 52 `uses:`, **34 em SHA de 40 caracteres**, 3 workflows reutilizáveis locais → **15 em tag major mutável** (`actions/checkout@v7` ×9, `actions/setup-python@v7` ×5, `actions/setup-node@v7` ×1; as majors foram bumpadas de v4/v5 para v7 sem mudar a forma). A metade recomendada está feita — `ruby/setup-ruby` em SHA nos 3 usos (`release.yml:202,903`, `winget-manifests.yml:42`). Mas a recomendação dizia para deixar `actions/*` em tag major **até existir config Dependabot para `github-actions`**, e essa config entrou por `2cdec4d` (2026-10-02), **a mesma janela de marcação**: `.github/dependabot.yml`, 118 B, `package-ecosystem: "github-actions"`, `interval: "weekly"`. A dispensa caiu no dia em que a marca foi posta; 63 dias depois as 15 seguem mutáveis, e os comentários de dívida de 2026-11-21 (`# not SHA-pinned: … pin after verifying the SHA`) **não existem mais** (`grep -rn 'not SHA-pinned' .github/workflows/*.yml` sai vazio) — a dívida saiu do texto sem sair do código

### Descartados por duplicação — 67

Detalhe por eixo nos relatórios. Distribuição: Eixo A 28 (13 pela Porta 5), B 13, C 7, D 10, E 9.
Três descartes de tipo distinto ficam registrados aqui para não serem redescobertos:

- **Refutados por evidência, não duplicados.** As referências "quebradas" a `workflow-detection`, `jquery`, `learn-nudge` e `model-identity/references/format.md` existem só em `CHANGELOG.md:601` e em relatórios históricos; `agents/mobile-test-specialist.md`, citado como inexistente, é a **opção A rejeitada** de `docs/development/adrs/0006-mobile-pipeline-architecture.md:17-18`.
- **`gov-claude-md-158-foundational-context-list-says-12-items-canonical-has-11`** foi proposto pelo Eixo D e revertido na consolidação — Porta 5 contra `docs-sync-claude-md-context-list-item-count-12-vs-11`.
- **As três "cargas duplicadas" do `orphan-skill-scan`** (`test-pyramid` ×2, `worktree` em `merge.md`) continuam falsos positivos do scanner, como em 2026-08-21 e 2026-08-28, e continuam custando 12 linhas de contexto por Stop.

---

## 2026-10-02 — Auditoria guardiã (verificação + 5 eixos)

Baseline `5e338d9` · baseline anterior `ef69da3` · **delta de 650 commits e 728 arquivos — o maior da
história do banco**. Fase 1: **68 de 133 (51%)** → 64 ✅ · 4 🟡 · **0 🔴**. Fase 1b: **97 de 97 (100%)**
→ 88 ainda reproduzem · 9 🟢 · 0 ⚰️ (**mortalidade de 9,3%**, a maior desde a consolidação).
21 achados originais · 56 candidatos descartados por duplicação. Eixo A: nenhum achado original.
Ver [o sumário executivo](2026-10-02/index.md).

### Agnosticismo de Stack (Eixo A) — 0

Varredura integral: 124 linhas de hit → 23 candidatos → **0 violações originais**. Dezessete dos 23
são itens do banco que seguem abertos. O eixo não tem mais o que descobrir em `agents/` e
`commands/` — tem o que executar. Detalhe em [01-agnosticismo-de-stack.md](2026-10-02/01-agnosticismo-de-stack.md).

### Referências e Consistência (`ref-*`, `docs-sync-*`) — 5

- `docs-sync-user-data-keep-root-omits-plugins-and-names-wrong-repo-only-skill` — **HIGH** — alvo: `CLAUDE-md/user-data.md` — `:105` diz que `KEEP_ROOT` é `agents scripts skills templates commands`, mas `install.sh:400` traz também `plugins`; `:99` nomeia `release-prep` como skill repo-only quando o symlink aponta para a skill distribuída (o repo-only é `repo-release-prep`, cuja colisão de nome já bloqueou um `devteam bind`); a tabela de exclusões não tem linha para `tests/`, `infra/`, `packaging/` nem `app/` — [report](2026-10-02/02-referencias-e-consistencia.md) — 📍 **Re-ancorado em 2026-12-05:** `CLAUDE-md/user-data.md:112` segue dizendo que `KEEP_ROOT` é `agents scripts skills templates commands` contra `scripts/install.sh:463` (`KEEP_ROOT=(agents scripts skills templates commands plugins)`); `release-prep` segue em `:106`
- `ref-relayout-quality-skills-list-cites-seven-nonexistent-shared-paths` — **MEDIUM-HIGH** — alvo: `commands/relayout.md` — `:35` ("Quality skills to apply before declaring done") lista 8 skills em `skills/shared/`, das quais só `frontend-done-checklist` existe ali; as outras 7 moram em `skills/design/*` e `skills/architecture/*` desde `c3f91be` (2026-08-09), então o relayout fecha sem os checks de design system, acessibilidade, CSS e padrões de componente — [report](2026-10-02/02-referencias-e-consistencia.md)
- `ref-orphan-skill-scan-blind-to-directory-form-skill-refs` — **MEDIUM-HIGH** — alvo: `helpers/orphan-skill-scan.sh` — `:72` casa só `skills/…/SKILL.md`, então toda referência na forma de diretório escapa da Fase 1 do scanner; com os 7 caminhos mortos de `relayout.md:35` na árvore o scan imprimiu `clean ✓`, e é por isso que eles sobreviveram 54 dias, três auditorias e centenas de hooks `Stop` — [report](2026-10-02/02-referencias-e-consistencia.md)
- `docs-sync-preferences-sync-lint-two-of-five-mirrors-key-presence-only` — **LOW-MEDIUM** — alvo: `helpers/preferences-sync-lint.sh` — `:28-31` tem `MIRRORS` com 2 dos 5 espelhos que `CLAUDE.md` lista, e `:58` só testa presença do nome da chave; o heredoc do `install.sh` — o único mirror que já driftou (`qa_browser`) — e o par `docs/user-preferences*.md` ficam fora do gate. **Refina:** `docs-sync-preferences-mirror-registry-names-readmes-omits-docs-pair` (o pai trata do registro no `CLAUDE.md`, este do gate) — [report](2026-10-02/02-referencias-e-consistencia.md)
- `ref-hooks-md-library-rows-omit-data-dirs-sh-sourced-by-ten-scripts` — **LOW-MEDIUM** — alvo: `CLAUDE-md/hooks.md` — `scripts/hooks/lib/` tem 10 arquivos e `data-dirs.sh` é o único sem linha "Shared library", apesar de ser o de maior fan-in (10 scripts) e de definir a resolução de `state-dir`/`memory-dir` entre layout 1 e 2 (ADR-0013). **Refina:** `ref-claude-md-hook-files-map-and-file-structure-omit-scripts-hooks-lib-session-summary-detect-shared-dep-of-two-hooks` (fan-in 2 lá, 10 aqui) — [report](2026-10-02/02-referencias-e-consistencia.md)

### Fluxos, Comandos e Automação (`flow-*`, `auto-*`) — 7

- `flow-install-cli-orphan-body-outside-main-aborts-every-run` — **HIGH** — alvo: `scripts/install-cli.sh` — `2b410af` colou 52 linhas (`:163-214`) fora de `main()` usando `$SOURCE`/`$VERSION`/`$CLI_HOME`/`$BIN_DIR`/`$PYTHON`, que o refactor anterior tornou locais minúsculas; sob `set -u` o script morre com `line 163: SOURCE: unbound variable` (reproduzido), `bash -n` passa, `test_install_cli.py` dá 8 falhas de 9 — o canal macOS/Linux sem Homebrew (ADR-0028) está 100% quebrado e o CI está vermelho no commit; a cópia de `auth-config.json` que o commit queria adicionar ficou no bloco morto — [report](2026-10-02/03-fluxos-e-comandos.md) — 🟢 **Resolved:** 2026-10-10 — resolvido por `5dcf340` ("fix(cli): remove stale duplicate install code from install-cli.sh"); no `HEAD` `bash scripts/install-cli.sh --help` sai 0, `main()` abre em `:27` e fecha em `:163`, e `:165` é `main "$@"` — não há corpo órfão
- `flow-store-install-ships-dev-auth-config-into-core-despite-sr-27` — **HIGH** — alvo: `packaging/windows-cli/build.py` — `committed_tree` (`:60-75,109`) copia `scripts/` inteiro sem `apply_strip`, e `install-cli.sh` faz o mesmo via `--from`; `store.py` não filtra, então `auth-config.dev.json` chega ao core e `entitlement.py:98-101,222-234` sobrescreve `environment` com `dev` — reproduzido: `devteam auth check --json` devolve `"environment": "dev"`, contra a garantia SR-27, e `04-packaging.sh:852` sai verde porque só inspeciona a árvore stripada — [report](2026-10-02/03-fluxos-e-comandos.md) — 🟢 **Resolved:** 2026-11-07 — resolvido por `0d37214` + `ebff2fe`: `scripts/lib/auth-config.dev.json` não existe mais no HEAD e `packaging/windows-cli/build.py:41` virou allowlist explícita (`CLI_LIB_FILES`) em vez de copiar `scripts/` inteiro
- `auto-release-workflow-has-no-guard-for-auth-config-placeholders` — **MEDIUM-HIGH** — alvo: `.github/workflows/release.yml` — `grep 'REPLACE-ME\|auth-config\|gate_mode'` sai vazio; nenhum job da tag preenche nem verifica os três `REPLACE-ME-PROD-*` de `scripts/lib/auth-config.json`, que `entitlement.py:141` usa para marcar `configured: false` — uma tag publicada hoje distribui o CLI nos três canais com login impossível, e quando `gate_mode` virar `enforce` todos os usuários ficam bloqueados — [report](2026-10-02/03-fluxos-e-comandos.md) — ⚰️ **Obsoleto:** 2026-11-07 — premissa refutada por `0d37214`: os `REPLACE-ME-PROD-*` deixaram de existir e `scripts/lib/auth-config.json` traz valores reais, com `entitlement.py:142` resolvendo `configured` = `True`. Não há mais nada para um job de tag preencher nem verificar
- `flow-install-provider-gate-fallback-fails-open-without-gate-lib` — **MEDIUM** — alvo: `scripts/install-provider.sh` — `:118-125` tem o fallback de gate de conta sem `else`: sem `devteam` no PATH não há gate, com crash ou exit 3/4 o corpo não traz `gate_mode`, e um JSON reformatado quebra o `grep` — um release em `enforce` se comporta como `allow`, contra o que `scripts/lib/auth-gate.sh:11-13` promete (SR-42) e na mesma classe de lacuna de paridade da ADR-0022 — [report](2026-10-02/03-fluxos-e-comandos.md)
- `flow-02c-double-dash-counted-as-scope-lets-npm-full-suite-through` — **MEDIUM** — alvo: `scripts/hooks/pre-tool-use/02c-full-suite-guard.sh` — `has_scope` aceita `--` como seletor; reproduzido em árvore limpa: `npm test` → exit 2, mas `npm test --` e `npm test -- --coverage` → exit 0, e `-- <flags>` é a forma mais comum de passar opções ao runner, então a suíte completa roda sem nudge — [report](2026-10-02/03-fluxos-e-comandos.md)
- `auto-review-agents-regex-duplicated-in-two-task-board-hooks-no-drift-gate` — **MEDIUM** — alvo: `scripts/hooks/pre-tool-use/04-task-board.sh` — `:33` e `post-tool-use/01-task-board.sh:32` repetem `REVIEW_TYPE_RE` com os quatro revisores, cuja fonte canônica é `review_triggers.py:17`; `grep -rn REVIEW_TYPE_RE tests` sai vazio e `agent-lint.sh` valida só `REVIEW_RESULT_AGENTS` — um revisor novo some do task board em silêncio — [report](2026-10-02/03-fluxos-e-comandos.md)
- `flow-update-md-v3-step-0-drops-documented-health-check-and-yes-flags` — **LOW-MEDIUM** — alvo: `commands/update.md` — `:28-29` documenta `--run-health-check`/`--skip-health-check`, mas o Passo 0 (`:38`, caminho v3 e padrão) manda rodar `devteam update` e **parar**, mapeando só `<version tag>`, `--no`, `--enable-auto` e `--disable-auto`; as linhas que honram as flags (`:133-135,172-174`) ficam no caminho v2, e `--yes` não é mapeado — [report](2026-10-02/03-fluxos-e-comandos.md)

### Agentes e Skills (`agent-*`, `skill-*`) — 3

- `agent-security-specialist-outside-review-result-set-task-board-blind-to-findings` — **MEDIUM-HIGH** — alvo: `agents/security-specialist.md` — `commands/review.md:42` o spawna sempre, com severidades `[CRITICAL]`/`[HIGH]`, mas ele não consta de `agent-lint.sh:115` (`REVIEW_RESULT_AGENTS`), de `review_triggers.py:17` (`REVIEW_AGENTS`), dos dois hooks de task board nem da spec, e seu `## Before You Finish` não pede o marcador `<!-- review-result: findings=N -->` — com `qa-specialist` e `code-reviewer` em `findings=0`, a coluna In Review fecha como aprovada e a vulnerabilidade desaparece do quadro — [report](2026-10-02/04-agentes-e-skills.md)
- `agent-review-agent-roster-hardcoded-in-five-places-no-canonical-home` — **MEDIUM** — alvo: `scripts/lib/devteam/review_triggers.py` — a lista dos quatro revisores vive em duas regexes bash, uma tupla Python, uma variável de lint e `docs/specs/task-board.md:325`, e nenhum gate cruza as cinco; a linha de `CLAUDE.md` sobre o marcador aponta para uma skill que não lista nome algum, e a tabela *Canonical Rule Homes* não tem linha para esse roster — [report](2026-10-02/04-agentes-e-skills.md)
- `agent-no-claude-attribution-restated-in-five-agents-frontend-dev-has-no-commit-rule` — **MEDIUM** — alvo: `agents/frontend-developer.md` — a regra de não-atribuição, cuja casa canônica é `conventional-commits/SKILL.md:44-52`, está reescrita em 5 corpos com 3 redações (`backend-developer:164`, `devops-specialist:177`, `technical-writer:192`, `database-specialist`, `mobile-developer`), enquanto `grep -n commit agents/frontend-developer.md` sai vazio — o agente de implementação de frontend commita sem a convenção e sem o aviso, e dois agentes com a duplicata estão em 211/211 linhas — [report](2026-10-02/04-agentes-e-skills.md)

### Economia de Tokens (`token-*`) — 6

- `token-pretooluse-04-task-board-13-forks-before-marker-exit-every-tool-call` — **MEDIUM-HIGH** — alvo: `scripts/hooks/pre-tool-use/04-task-board.sh` — `:19-20` promete que "no python is forked" para outras ferramentas, mas `ANY_TOOL_RE` (`:49`) casa quase tudo e `:88` faz `source task-board.sh` + `init` (`git rev-parse`, 2 `sed`, 2 subshells) + `session_id` (`grep|head|sed`) **antes** do `[ -f marker ] && exit 0`; medido com `strace`: 14 execves e 31–33 ms por `Read`, contra 4–5 ms do 02b/02c, ~1/3 dos 91 ms do dispatcher, 9–30 s por sessão — [report](2026-10-02/05-economia-tokens.md)
- `token-python-sh-uname-forked-twice-per-source-uncached-on-linux-macos` — **MEDIUM** — alvo: `scripts/lib/python.sh` — `:27` resolve plataforma com `$(uname -s)` dentro de `_dta_is_windows`, chamada em `:75` e `~:111` (2× por `source`), e no Linux/macOS nada é exportado, então o cache nunca se arma; 4 dos 42 execves de um `PreToolUse` de `Read` são `uname`, ~5 ms por `source`, em 8 dispatchers mais `state.sh`/`telemetry-guard.sh`/`self-heal.sh` — `$OSTYPE` é builtin e cobre os três casos (`msys`, `cygwin`, `linux-gnu`) — [report](2026-10-02/05-economia-tokens.md)
- `token-hook-dispatchers-basename-dirname-forks-per-subscript-iteration` — **MEDIUM** — alvo: `scripts/hooks/pre-tool-use.sh` — `~:38` faz `$(basename "$script")` uma vez por arquivo do glob, num filtro que existe justamente para ser barato ("every single tool call", `:29-33`); `strace` de um `Read`: 7 `basename` + 8 `dirname` de 42 execves (~8 ms), e `_disabled-01-check-updates.sh` (89 linhas, morto) custa 1 `basename` por chamada — `${script##*/}` e `${BASH_SOURCE[0]%/*}` resolvem sem processo — [report](2026-10-02/05-economia-tokens.md)
- `token-plan-mode-execution-strategy-gate-duplicates-orchestration-loaded-by-26` — **MEDIUM** — alvo: `skills/shared/plan-mode/SKILL.md` — `:151-206` (56 linhas, 3.202 B de 14.853 B) repetem os cinco passos de `orchestration/SKILL.md:13-48`, incluindo o mesmo `python3 -c` e o mesmo quiz; o gate é exigido só por `software-architect.md:62` e `commands/architect.md:30`, mas o skill é carregado por 7 agentes + 19 comandos, e `interaction-patterns:190` aponta o `plan-mode` como casa canônica enquanto o architect aponta o `orchestration` — duas fontes canônicas, ~83 KB de contexto por rodada. **Refina:** `token-plan-mode-skill-131-lines-loaded-by-7-agents-unconditionally` — [report](2026-10-02/05-economia-tokens.md)
- `token-pretooluse-02c-sed-tr-head-forks-before-runner-gate-on-every-bash-call` — **MEDIUM** — alvo: `scripts/hooks/pre-tool-use/02c-full-suite-guard.sh` — `:30` (`printf|sed|head`) e `:182` (`tr|sed`) rodam sem nenhum teste prévio por substring de runner, então todo comando `Bash` paga 4 forks; medido: 18 ms num `Bash` trivial contra 5 ms num `Read`, +13 ms por chamada, ~2,6 s a cada 200 — [report](2026-10-02/05-economia-tokens.md)
- `token-02b-telemetry-resolves-state-for-every-bash-call-needs-devteam-substring` — **LOW-MEDIUM** — alvo: `scripts/hooks/pre-tool-use/02b-telemetry.sh` — `:37-39` aceita `Bash` e segue para resolver `MAIN_REPO_ROOT` (`:52-56`), state-dir, prefs e consent guard (`:68-69`) **antes** de `:80-90` conferir `/devteam:` no payload; medido: 29 ms num `Bash` trivial contra 4,5 ms num `Read`, 7 forks por chamada, inclusive com telemetria desligada. **Refina:** `flow-telemetry-pre-tool-use-02-runs-on-every-tool-call-without-batching-or-deduplication-burns-200ms-per-burst-session` — [report](2026-10-02/05-economia-tokens.md)

### Descartados por duplicação — 56

Distribuição: Eixo A 30 (17 pela Porta 5) · B 6 · C 5 · D 6 · E 9. A lista nominal, com porta e
razão, está ao fim de cada relatório de eixo. Dois descartes de tipo distinto ficam registrados aqui:

- **`agent-cloudflare-api-skill-unreachable` caiu na Porta 2 por ser falso positivo do próprio auditor** — a skill é carregada por `devops-specialist`, `backend-developer` e `security-specialist`.
- **`99b-archive-index sem fast-path` e `stop/03c-03d-03e re-forkam git` caíram na Porta 3 contra a lista de hipóteses já refutadas por evidência** — exatamente o que a seção de descartes existe para impedir que o próximo pass redescubra.
- **O regex semente do Eixo A produz 5:1 de ruído** (124 linhas para 23 grupos). Ancorar os termos curtos com `\b` cortaria os falsos positivos de `nest`/`express`/`rails`/`spring` sem perder cobertura.

## 2026-10-10 — Auditoria guardiã (verificação + 5 eixos)

Baseline `349f18c` · baseline anterior `5e338d9` · delta de **62 commits e 183 arquivos**,
concentrados em `app/` (52) e `scripts/lib` (23) — duas subárvores com **uma única menção** nos 287
fingerprints do banco. **Nenhuma marca de execução nova em 8 dias.** Fase 1: **76 de 153 (50%)**
(todos os HIGH/MEDIUM-HIGH + 30% do resto) → 64 ✅ · 6 🟡 · 6 🔴 (**84,2% confirmado, 1,3%
reaberto novo** — as outras 5 🔴 já estavam reabertas). Fase 1b: **109 de 109 (100%)** →
**1,8% de mortalidade** (2 🟢, contra 9,3% no pass anterior). **10 fingerprints abertos mediram
pior que no registro** e 5 precisaram de re-ancoragem. Eixo A: nenhum achado original (124 hits →
23 candidatos → 0 violações, terceiro pass seguido em zero). **3 achados originais** · 30
candidatos descartados de 33. Ver [o sumário executivo](2026-10-10/index.md).

> **Reabertura do pass:** a marca ✅ de 2026-09-11 em
> `docs-sync-reports-index-preamble-declares-archive-index-trigger-less-while-stop-99b-dispatches-it`
> é 🔴 — nenhum commit da janela tocou o alvo, e o preâmbulo deste arquivo (`:23-26`) segue
> afirmando que `helpers/archive-index.sh` não tem gatilho, contra
> `scripts/hooks/stop/99b-archive-index.sh`. **A correção é um pass de execução, não deste.**

### Agnosticismo de Stack (Eixo A) — 0

Varredura integral: 124 linhas de hit → 23 candidatos → **0 violações originais**. Treze caíram
pela regra do próprio eixo (tabelas de detecção, blocos "Example") ou por ruído léxico do regex
(`react` dentro de `reactive`/`Auto-reactivation`), seis pela Porta 5 e quatro pela Porta 3. Os 10
acoplamentos genuínos de `agents/`/`commands/` seguem registrados e abertos. Detalhe em
[01-agnosticismo-de-stack.md](2026-10-10/01-agnosticismo-de-stack.md).

### Referências e Consistência (Eixo B) — 0

Sete gates rodados, todos limpos (um deles limpo errado: `orphan-skill-scan`, cego à forma de
diretório, com os 7 caminhos mortos de `relayout.md:35` na árvore). Checagens mecânicas adicionais
sem achado: `name:` ≠ basename em 0 de 155 skills · 0 nomes duplicados entre categorias · índice do
wiki com 51 entradas e 51 linhas, zero órfãs nos dois sentidos · 29 ADRs sem colisão, e
`scripts/new-adr.sh:74-78` deriva o próximo número do máximo, não da contagem. Seis candidatos
descartados (4 Porta 5, 2 Porta 3) em
[02-referencias-e-consistencia.md](2026-10-10/02-referencias-e-consistencia.md).

### Fluxos, Comandos e Automação (`flow-*`, `auto-*`) — 2

- `auto-ipc-trusted-sender-rule-has-no-gate-only-a-wiki-note-to-grep` — **MEDIUM-HIGH** — alvo: `app/src/main/security.ts` — as quatro casas de registro de IPC passam pelo `trustedHandler` (`ipc.ts:393-394`, `notificationIpc.ts:28-29`, `taskBoardIpc.ts:74-75`, `accountIpc.ts:123`), mas nenhum passo de `05-app.sh` (preflight, pin de node, contrato de scripts, `npm ci`, typecheck, lint, build, testes) lê `ipcMain.handle`; a única proteção é a seção *Gotchas* de `docs/wiki/electron/ipc-channels-need-the-trusted-sender-check.md:45` mandando rodar o grep à mão depois de cada rebase, escrita depois de o incidente já ter acontecido (`:3` — "found by grep only | 2026-09-30"); o check qualifica como `blocking` hoje pela ENFORCEMENT POLICY de `01-lint.sh:11-13` — [report](2026-10-10/03-fluxos-e-comandos.md)
- `auto-stamp-code-signed-cjs-outside-every-js-gate-in-the-tree` — **MEDIUM** — alvo: `.github/scripts/release/stamp-code-signed.cjs` — único arquivo JS/TS da árvore sem gate algum: `app/package.json:15` (`eslint .`) roda com `cwd = app/`, `01-lint.sh:139` (`SHELLCHECK_TARGETS`) só vê `*.sh` e `03-python.sh:16-17` só vê python; é executado duas vezes num release (`release.yml:768`, `:835`) para reescrever `app/src/main/build-info.ts` por um `replace` ancorado na linha literal `export const CODE_SIGNED = false;` (`:21`), então uma reformatação de `build-info.ts:14` mata a tag depois do build assinado do macOS — e os dois renderizadores python do mesmo diretório ganharam `tests/test_release_render.py` exatamente por esse motivo — [report](2026-10-10/03-fluxos-e-comandos.md)

### Agentes e Skills (Eixo D) — 0

Medições dentro dos limites que a árvore declara: maior agente 211 (`AGENT_LIMIT=211`), maior skill
435 (`SKILL_LIMIT=500`), `agent-lint` limpo. Dois candidatos descartados — três agentes no teto
exato já é `agent-three-at-exactly-211-line-ceiling-zero-headroom-for-additions` (Porta 1), e a
suposta segunda casa do protocolo do wiki (`project-context/references/wiki.md`) tem 9 linhas e é
um ponteiro, não cópia (descarte por mérito). Detalhe em
[04-agentes-e-skills.md](2026-10-10/04-agentes-e-skills.md).

### Economia de Tokens (`token-*`) — 1

- `token-wiki-retrieval-index-13-7kb-read-whole-by-18-agents-with-no-cap` — **MEDIUM-HIGH** — alvo: `skills/shared/project-context/SKILL.md` — `docs/wiki/README.md` tem 13.715 B / 51 linhas de índice contra 1.757 B / 6 linhas em 2026-09-27 (`3b9ba317`), **7,8× em 9 dias**, ~269 B por linha, sem inflexão e sem teto; a skill manda **grepar** em `:114` e **ler** em `:151`, e é `:151` que justifica o desenho com "context cost stays flat as the wiki grows" — verdadeiro sob a primeira leitura, falso sob a segunda, que custa ~3.430 tokens por spawn nos 18 agentes que carregam `project-context` e ~24.000 num `/devteam:fullstack` — 📊 **Mediu pior em 2026-12-05:** `docs/wiki/README.md` = **48.335 B**, **3,52×** o registro (27.768 em 2026-11-07, 29.148 em 2026-11-28), e os consumidores subiram de 18 para **19 de 19** agentes que carregam `project-context`. Nota: `grep -c wiki agents/*.md` acha o termo em só 3 corpos — a leitura chega pela skill (`:151`), não por menção direta; não tratar os 3 como refutação; para o outro índice sempre carregado o repositório já resolveu isso (`SKILL_DESC_LIMIT=95` em `agent-lint.sh:92`), enquanto `wiki-format.md:118` proíbe até contar as entradas — [report](2026-10-10/05-economia-tokens.md) — 📍 **Re-medido em 2026-11-28:** `docs/wiki/README.md` em **29.148 B** (27.768 em 2026-11-14, 13.715 no registro) — **2,1× o original**, +5% em sete dias, ainda sem teto

### Descartados por duplicação — 30 de 33 candidatos

Distribuição: Eixo A 23 (13 pela regra do eixo ou ruído do regex · 6 Porta 5 · 4 Porta 3) ·
B 6 (4 Porta 5 · 2 Porta 3) · C 1 (Porta 5) · D 2 (1 Porta 1 · 1 por mérito) · E 1 (Porta 5).
A lista nominal, com porta e razão, está ao fim de cada relatório de eixo. Três descartes de tipo
distinto ficam registrados aqui:

- **Um gate que valide o índice do wiki contra as entradas em disco caiu na Porta 3** contra
  `auto-no-gate-validates-claude-md-file-structure-tree-against-real-tree-…` (mesma causa raiz,
  mesma remediação). É o descarte mais doloroso do pass: a árvore está limpa hoje — 51 entradas, 51
  linhas, zero órfãs nos dois sentidos — que é exatamente a condição para um check `blocking`, e o
  delta adicionou 12 entradas em um dia. **A execução do fingerprint-pai deve cobrir o wiki no
  mesmo helper.**
- **A quinta recorrência da árvore de File Structure do `CLAUDE.md` caiu na Porta 5** —
  `.github/scripts/release/` enumera 1 de 5 arquivos, `scripts/lib/devteam/` 20 de ~44, e `infra/`
  não tem linha nenhuma apesar de hospedar as Edge Functions que emitem o entitlement assinado da
  ADR-0029.
- **Quatro hipóteses foram refutadas por evidência** e estão listadas em
  `2026-10-10/03-fluxos-e-comandos.md`: o quoting de `cmd.exe` com barra final em
  `shellQuote.ts:62-65` não reproduz · nenhum canal IPC novo do delta está sem guarda · o job
  Windows **verifica** Authenticode (`release.yml:846-866`) · `codex_hooks_merge.py` e
  `permission_rules.py` ficam fora do `compileall` de `03-python.sh:16` mas são importados por
  testes que o mesmo gate roda.

---

## 2026-10-17 — Auditoria guardiã (verificação + 5 eixos)

Baseline `bb0e883`, re-fixado no meio do pass depois que 46 commits entraram sobre o `78c11a6`
original. Delta de **76 commits e 157 arquivos** desde `349f18c`, o maior em `skills/shared` (21)
e `commands/` (30) desde a consolidação: camada de spec (ADR-0037), reuse-lint com escopo e
severidade (ADR-0036), sequência de planejamento (ADR-0035), dois comandos novos
(`/devteam:spec`, `/devteam:sprint`), um sub-script de `Stop` novo (`03f-spec-lint.sh`) e uma
biblioteca de hook nova (`lib/warn-once.sh`). Fase 1: **71 de 142 (50%)** → 66 ✅ · 5 🟡 ·
**0 🔴**. Fase 1b: **111 de 111 (100%)** → **0% de mortalidade**, com os 11 alvos tocados pelo
delta todos reproduzindo. Eixo A: nenhum achado original (125 hits → 2 candidatos → 0 violações).
Ver [o relatório do pass](2026-10-17/index.md).

### References and Consistency (`docs-sync-*`) — 2

- `docs-sync-preferences-retire-checklist-restates-mirror-list-omits-docs-pair-and-invents-readme-row` — **MEDIUM-HIGH** — alvo: `CLAUDE-md/preferences.md` — `:42` manda remover a chave "de todos os espelhos listados em CLAUDE.md § User Preferences" e reescreve a lista errada nos dois sentidos: omite `docs/user-preferences.md` / `docs/user-preferences.pt-BR.md`, que são linhas reais de `CLAUDE.md:395`, e inventa uma "`README.md` worktree table" que não existe (`grep worktree_active README*.md` → vazio); sem gate, uma chave aposentada sobrevive nos dois docs de usuário — [report](2026-10-17/02-referencias-e-consistencia.md)
- `docs-sync-hooks-md-warn-once-library-row-omits-03f-spec-lint-contradicting-line-41` — **MEDIUM** — alvo: `CLAUDE-md/hooks.md` — `:121` diz que `lib/warn-once.sh` é carregada por `03c-reuse-lint.sh` e `03e-adr-gap-check.sh`, enquanto `:41` do mesmo arquivo nomeia os três consumidores e `grep -ln warn-once scripts/hooks/stop/*.sh` confirma `03f-spec-lint.sh:60`; a tabela de bibliotecas é o índice de fan-in e diz dois onde são três — [report](2026-10-17/02-referencias-e-consistencia.md)

### Flows, Commands and Automation (`auto-*`, `flow-*`) — 3

- `auto-03f-spec-lint-warn-signature-omits-worktree-root-silences-sibling-worktrees` — **MEDIUM-HIGH** — alvo: `scripts/hooks/stop/03f-spec-lint.sh` — `:58` assina o aviso só com a saída do lint, que é relativa à raiz (`scripts/lib/spec_lint.py:43`), enquanto o marcador vive no state dir do checkout principal (`lib/warn-once.sh:24`) e é compartilhado por todos os worktrees; o irmão `03c-reuse-lint.sh:52-56` inclui `$REPO_ROOT` com um comentário explicando este risco, e numa onda de `/devteam:sprint` (um worktree por tarefa, em paralelo) o WARN chega a uma tarefa e é silenciado nas outras — [report](2026-10-17/03-fluxos-e-comandos.md)
- `auto-warn-once-reset-never-called-by-03e-and-03f-cleared-warning-never-returns` — **MEDIUM** — alvo: `scripts/hooks/stop/03f-spec-lint.sh` — `grep -rn warn_once_reset scripts/hooks/` devolve uma única chamada (`03c-reuse-lint.sh:46`); `03f` sai limpo em `:13`, `:16`, `:24` e `:35` e `03e` em `:23`, `:33`, `:43` e `:103` sem nunca esquecer a assinatura, então um aviso resolvido e depois reintroduzido com os mesmos bytes fica mudo para sempre, contra o contrato em `lib/warn-once.sh:30-32` — [report](2026-10-17/03-fluxos-e-comandos.md)
- `flow-spec-command-step6-item5-inlined-into-item4-breaking-its-own-cross-reference` — **LOW-MEDIUM** — alvo: `commands/spec.md` — `:53` traz "4. … in one `AskUserQuestion`. 5. Session summary and hand-off …" numa linha só, então o passo de fechamento de sessão não renderiza como item de lista e o "skip items 4 and 5" de `:55` aponta para um item que não existe — [report](2026-10-17/03-fluxos-e-comandos.md)

### Agents and Skills (`skill-*`) — 1

- `skill-spec-gate-touches-accepts-database-layer-with-no-test-author-in-any-track` — **MEDIUM-HIGH** — alvo: `skills/shared/spec-gate/SKILL.md` — `:27` e `scripts/lib/spec_lint.py:21` tratam `database` como layer de primeira classe em `touches` (fora da tupla é ERROR), mas as três listas de autor de teste — `:126`, `:132` ("backend, frontend, and mobile alike") e `commands/spec.md:44` — cobrem três tracks; uma spec `touches: [database]` entra no Step 5 sem agente para spawnar e, ao chegar a `implemented`, dispara o WARN de `check_coverage` (`spec_lint.py:282-293`) a cada `Stop` sobre uma lacuna que nenhum agente tem mandato para fechar — [report](2026-10-17/04-agentes-e-skills.md)

### Token Economy (`token-*`) — 1

- `token-spec-gate-17kb-loaded-whole-by-six-execution-agents-that-scope-two-sections` — **MEDIUM** — alvo: `skills/shared/spec-gate/SKILL.md` — 17.463 B / 248 linhas (102 antes deste delta), 2ª maior skill de `skills/shared/`, sem `references/`; quatro coding agents a carregam inteira por § Scope Lock (1.250 B, 7,2%) e dois test specialists por § Test-First Derivation + § Traceability (2.868 B, 16,4%), o que dá **94.042 B de ~90% fora de escopo** num `/devteam:fullstack` com spec que spawna os seis, multiplicado por tarefa numa onda de sprint — [report](2026-10-17/05-economia-tokens.md)

## 2026-10-24 — Auditoria guardiã (verificação + 5 eixos)

Delta de 98 commits e 704 arquivos desde `bb0e883`, com o working tree carregando 79 arquivos
modificados durante todo o pass — toda evidência foi lida de `git show HEAD:<path>`. Fase 1:
75 de 152 (49,3%) → 61 ✅ · 1 🟢 · 9 🟡 · 4 🔴, **0 reaberta nova**. Fase 1b: 118 de 118 (100%),
mortalidade 0,85%. Eixos C, D e E: nenhum achado original.
Ver [o relatório do pass](2026-10-24/index.md).

### Agnosticismo de Stack (`agent-*`) — 1

- `agent-product-analyst-step6-gates-isolated-infra-on-docker-and-inlines-compose-probe` — **MEDIUM** — alvo: `agents/product-analyst.md` — `:151-155`, sob `## Step 6 — Sprint Generation`, condiciona o modelo de isolamento do Parallel Execution Plan a "the project uses Docker" e inlina `ls docker-compose.yml docker-compose.yaml compose.yml compose.yaml`, duas linhas antes de mandar "do not restate the mechanics"; `agents/setup-assistant.md:66` demonstra o padrão correto, delegando a sonda a `stack-detection` "so no agent re-probes" — [report](2026-10-24/01-agnosticismo-de-stack.md)

### Governança (`gov-*`) — 1

- `gov-interaction-mode-key-ungated-and-undocumented-outside-commands-json` — **MEDIUM-HIGH** — alvo: `scripts/lib/commands.json` — a chave reescreve o corpo de todo comando no render do Codex (`scripts/lib/render_provider.py:223-225,240,332`), decidindo entre rotear para `/plan` e degradar para lista numerada, mas não tem gate (`git grep interaction_mode HEAD -- helpers/ .github/` → vazio) nem menção em `CLAUDE.md`/`CLAUDE-md/` (0 ocorrências); a chave irmã `plan_gate` tem as duas defesas (`CLAUDE-md/commands.md:58`, `helpers/agent-lint.sh:374`) — [report](2026-10-24/02-referencias-e-consistencia.md)

---

## 2026-11-07 — Auditoria guardiã (verificação + 5 eixos)

Pass guardião contra o **terceiro maior delta do banco** — 154 commits e 880 arquivos desde
`b64428b` —, com a árvore suja (10 modificados + 2 diretórios não rastreados) durante todo o pass;
toda evidência veio de `git show HEAD:<path>` nos arquivos sujos. Fase 1: **75 de 152 (49,3%)**
(todos os 42 HIGH/MEDIUM-HIGH + 30% do resto, `seed=20261107`) → 60 ✅ · 12 🟡 · 3 🔴
(**80,0% confirmado, 0% reaberto novo** — terceiro pass consecutivo em zero; as 3 🔴 e 5 das 12 🟡 já
carregavam anotação). Fase 1b: **130 de 130 (100%)** → **3,85% de mortalidade** (4 🟢 + 1 ⚰️, a
segunda maior desde a consolidação), e o número não é imobilidade: **71 dos 130 alvos abertos (55%)
foram tocados pelo delta e 66 desses 71 seguem reproduzindo**. **24 fingerprints abertos mediram
pior** — o triplo do recorde anterior (`interaction-patterns` +240% agregado, `docs/wiki/README.md`
13.715→27.768 B, `CHANGELOG.md` 441→2.463 ln, `session-start.sh` 118→460 ln, `install.sh`
503→1.405 ln, índice de skills 12.751→19.360 chars). Eixo A: **nenhum achado original** (130 hits →
27 candidatos → 0 violações; quarto zero em cinco passes, e estrutural — os 5 arquivos novos de
`agents/`/`commands/` são agnósticos por verificação direta). **19 achados originais**, 51
candidatos descartados por duplicação (incluindo **2 pares fundidos na deduplicação cross-eixo** e
2 premissas refutadas por evidência própria). O achado principal não é de código: a cópia instalada
versionada em `.dev-team-agents/` está 5 dias atrás da fonte, e são os symlinks dela que as sessões
deste repo carregam — `/devteam:orchestrate`, o agente `orchestrator` e o plumbing de supervisão do
ADR-0062 são inalcançáveis aqui. Ver [o relatório do pass](2026-11-07/index.md).

### Referências e Consistência (`gov-*`, `docs-sync-*`, `ref-*`) — 3

- `gov-committed-install-copy-stale-vs-source-no-gate` — **HIGH** — alvo: `.dev-team-agents/` — a cópia instalada versionada (666 arquivos) é o que os 168 symlinks de `.claude/` resolvem e está 5 dias atrás da fonte: **58 de 664 arquivos divergem** e **16 arquivos-fonte não têm contrapartida alguma** (`agents/orchestrator.md`, `commands/orchestrate.md`, `03b-staged-secret-guard.sh`, `subagent-supervise.sh`, `subagent-stop/00-supervision.sh`, `lib/subagent-supervision.sh`, `graph.py`, `tools.py`, `default_agent.py`, `tool-pins.json`, `provision-tools.sh`, 4 `seo-optimization/references/*.md`); `ls .claude/commands/devteam/orchestrate.md` → `No such file or directory`, e o guard do ADR-0059 sobrevive só pela entrada legada de caminho relativo que `scripts/install.sh:600` documenta como não confiável; nenhum gate compara os dois lados — 📊 **Mediu muito pior em 2026-12-05:** `diff -rq` fonte × cópia dá **290 entradas divergentes** (`scripts/` 258, `skills/` 21, `commands/` 9, `agents/` 2) contra as 58 de 664 do registro, e `scripts/` tem **438 arquivos na fonte × 288 na cópia = 150 sem contrapartida** (eram 16 no total). `orchestrate.md`/`orchestrator.md` e `.claude/commands/devteam/orchestrate.md` agora existem, então essa evidência específica caiu; o achado reproduz com folga pelo resto — [report](2026-11-07/02-referencias-e-consistencia.md)
- `docs-sync-agent-reference-omits-orchestrator-and-18-agent-count-claims` — **HIGH** — alvo: `docs/agents.md` — `grep -c orchestrator docs/agents.md` → 0 (e idem no pt-BR): a tabela § Team tem 18 linhas e § Agent Descriptions 18 entradas contra 19 arquivos em `agents/`; quatro superfícies vivas afirmam a contagem errada (`README.md:15,285`, `README.pt-BR.md:15,285`, `docs/install-codex.md:15`, `docs/install-opencode.md:13`) enquanto `render_provider.py:861` renderiza o 19º como `mode: primary`; `02-readme-sync.sh` passa verde porque a omissão está espelhada nos dois idiomas — [report](2026-11-07/02-referencias-e-consistencia.md)
- `ref-readme-sync-pair-discovery-does-not-exclude-worktrees` — **LOW** — alvo: `.github/scripts/ci/02-readme-sync.sh` — o `find` de `:211` exclui `.git` e `node_modules` mas não `.worktrees/`, então à mão o gate valida 12 pares em vez de 6; o irmão no mesmo diretório já adotou a convenção (`secret_scan.py:26` `SKIP_DIRS` inclui `.worktrees`). Sem consequência no CI (única invocação, `ci.yml:107`, em checkout limpo) — [report](2026-11-07/02-referencias-e-consistencia.md)

### Fluxos e Comandos (`flow-*`, `auto-*`, `gov-*`) — 8

- `flow-orchestrator-route-table-covers-10-of-42-commands-no-gate` — **MEDIUM-HIGH** — alvo: `agents/orchestrator.md` — a tabela `:44-51` nomeia 10 dos 42 comandos e fecha com um catch-all que manda orquestrar ad-hoc, contra o próprio `:42` ("reuse the flow that already exists for it instead of improvising one") e contra a regra MANDATORY de `skills/shared/auto-routing/SKILL.md:32` (arquitetura → `architect`, escolha de engine → `dba`); com `orchestrator_default` ligado (ADR-0062) toda sessão Claude Code roteia por essa tabela e 32 comandos perdem os gates próprios (PLAN GATE `required` em `refactor`, `architect`, `adr`, `spec`, `release-qa`); nada confere a tabela contra `commands/` nem contra `scripts/lib/commands.json` — [report](2026-11-07/03-fluxos-e-comandos.md) — 📍 **Re-medido em 2026-11-28:** `agents/orchestrator.md:46-50` segue nomeando **10** comandos, e `commands/` passou a **47** arquivos — os cinco comandos novos do delta (`brief`, `brand`, `briefing`, `design-system`, `layout`) não entraram na tabela
- `flow-commit-md-no-branch-for-adr-0059-secret-guard-refusal` — **MEDIUM-HIGH** — alvo: `commands/commit.md` — `grep -n "gitleaks\|ADR-0059" commands/commit.md` → 0: o único comando que executa commits não conhece o gate que os recusa (`03b-staged-secret-guard.sh:217-226`, exit 2, e `:25` declara que não há escape hatch), e a opção que oferece em `:158` ("Commit anyway") é inalcançável por desenho — um falso positivo deixa o comando em loop; em paralelo o item 5 de `skills/shared/feature-learn/SKILL.md:102` roda o mesmo gitleaks sem escopo e pode desindexar silenciosamente um arquivo de código do usuário — [report](2026-11-07/03-fluxos-e-comandos.md)
- `gov-seed-scan-regex-blind-to-flutter-swift-kotlin-rn-dotnet-rust-supabase` — **MEDIUM-HIGH** — alvo: `docs/reports/_prompt-auditoria.md` — o regex semente obrigatório do Eixo A (`:143-146`) não tem `flutter`, `swift`, `kotlin`, `react native`, `dotnet`, `rust` nem `supabase`: `grep -rinE` por esses termos em `agents/ commands/` devolve **36 linhas** invisíveis à varredura, entre elas `commands/sprint.md:74` (reescrita neste delta) e `commands/spec.md:44` ("Flutter/native" numa linha de spawn, zero hits sob a semente); os passes que registraram "Eixo A: nenhum achado original" nunca tiveram essas 36 no denominador — [report](2026-11-07/03-fluxos-e-comandos.md)
- `flow-hook-prefs-gates-three-precedence-orders-raw-grep-no-helper` — **MEDIUM** — alvo: `scripts/hooks/lib/data-dirs.sh` — quatro hooks decidem "esta preferência `*_active` está false?" com três precedências diferentes: `session-start.sh:452` só MAIN (com `grep -qE` cru sobre o JSON), `post-tool-use/04-branch-overlap.sh:41-46` worktree antes de MAIN (com comentário afirmando o oposto do código abaixo), `03-repair-detect.sh:46-47` e `user-prompt-submit/05-recall.sh:46-47` MAIN antes de worktree; não existe helper de gate em `data-dirs.sh`, só `devteam_prefs_file` — [report](2026-11-07/03-fluxos-e-comandos.md)
- `flow-findings-gate-dispatch-keyed-to-hardcoded-pt-br-labels-in-four-commands` — **MEDIUM** — alvo: `commands/backend.md` — a tabela de despacho que decide quais agentes re-spawnar (`:85-89`) é keyed por rótulos literais em português (`Aplicar todos`, `Não aplicar nada agora`, `Outro`) que o próprio `:66` manda renderizar no idioma do usuário, cujo default de instalação é `en`; dois dos cinco ramos (`Code Review`, `QA`) não casam literalmente com rótulo nenhum nem em português; mesmo padrão em `frontend.md`, `fullstack.md`, `mobile.md` — [report](2026-11-07/03-fluxos-e-comandos.md)
- `flow-install-md-yes-strip-rule-listed-after-the-branch-it-must-precede` — **LOW-MEDIUM** — alvo: `commands/install.md` — a regra "`--yes` → drop it before parsing" é o quarto item (`:24`) de uma lista lida em ordem, depois do ramo "one or more space-separated names" (`:23`) que `install all --yes` casa primeiro: vira `devteam tools install all --yes` → nome desconhecido → exit 2, contra a promessa do CHANGELOG de que a flag "is accepted and ignored"; `--yes` sozinho não tem ramo após o descarte — [report](2026-11-07/03-fluxos-e-comandos.md)
- `auto-subagent-start-stop-dispatchers-opposite-exit-policies-undocumented` — **LOW-MEDIUM** — alvo: `scripts/hooks/subagent-start.sh` — o cabeçalho afirma as duas coisas: `:5` "a non-zero exit from any sub-script is propagated" e `:8` "Exits 0 always on its own"; o código `:37-42` propaga, enquanto o irmão `subagent-stop.sh:5-6,50` força `exit 0` **e registra a razão** ("an exit 2 on a stop event would keep a Codex child running"); a divergência de política entre os dois dispatchers criados no mesmo delta não tem razão escrita — [report](2026-11-07/03-fluxos-e-comandos.md)
- `flow-down-md-restates-two-local-environment-stop-rules-it-forbids-restating` — **LOW** — alvo: `commands/down.md` — `:13` manda "do not restate its rules" e `:19`/`:23` reescrevem os steps 3 e 5 de `skills/devops/local-environment/SKILL.md` § Stop, duas das três etapas do comando — [report](2026-11-07/03-fluxos-e-comandos.md)

### Agentes e Skills (`gov-*`, `agent-*`, `ref-*`) — 5

- `gov-supervision-gate-demands-review-marker-in-documented-no-marker-cases` — **HIGH** — alvo: `scripts/hooks/lib/subagent-supervision.sh` — `:56` testa só `agent in REVIEWERS` sem olhar o tipo de passagem, então bloqueia exatamente os três casos em que a casa canônica manda **não** emitir marcador (`review-result/SKILL.md:26` passagem que não rodou, `:28` router `BOTH`, `seo-specialist.md:90` resposta advisory), e `:81-82` sugere "`0 when clean`": o agente reemite com `findings=0` e `docs/specs/task-board.md:413` resolve a janela como `"passed"` — uma QA que não rodou e um router que só delegou passam a ler como revisão aprovada, o falso positivo que `:659` item (5) existe para impedir — [report](2026-11-07/04-agentes-e-skills.md)
- `agent-orchestrator-session-guard-signal-fails-under-nested-spawn` — **MEDIUM-HIGH** — alvo: `agents/orchestrator.md` — `:21` detecta spawn aninhado por "If you have no tool to spawn agents", enquanto `docs/development/adrs/0062-….md:19` declara que "Claude Code lets a subagent spawn subagents up to three levels deep" e `:39-40` nomeia esse mesmo guard como "the runtime defense" no Claude Code: as duas não podem ser verdadeiras, e o guard só dispara no opencode, onde `mode: primary` já bloqueia o spawn; `agent-lint.sh:449-459` cobre só o que está escrito no repo, não um `subagent_type: orchestrator` digitado pelo usuário — [report](2026-11-07/04-agentes-e-skills.md)
- `agent-orchestrator-missing-from-plan-mode-loaders-gate` — **MEDIUM-HIGH** — alvo: `helpers/agent-lint.sh` — `PLAN_MODE_LOADERS` (`:374`) tem 7 nomes e `grep -ln plan-mode/SKILL.md agents/*.md` devolve 8: `agents/orchestrator.md:32` carrega a skill e está fora do gate, contra o que `CLAUDE.md:206` afirma cobrir ("an agent's plan-mode load"); na rota `orchestrator_default` (ADR-0062 decisão 3) `commands/orchestrate.md` nunca é lido, então essa linha é o único ponteiro para `plan-mode` e se cair nenhum gate falha — a sessão default perde § Task List Mirroring — [report](2026-11-07/04-agentes-e-skills.md)
- `agent-orchestrator-route-has-no-path-to-architecture-work` — **MEDIUM-HIGH** — alvo: `agents/orchestrator.md` — **Refina:** `flow-orchestrator-route-table-covers-10-of-42-commands-no-gate` — sub-escopo não descrito no pai: para arquitetura o catch-all de `:51` é **inexecutável**, não apenas subótimo — ele restringe a "agents from the Agent Roster only" e o roster não tem `software-architect` (`agent-lint.sh:442` `ROSTER_EXEMPT`), enquanto `orchestration/SKILL.md:178` exige que todo `subagent_type` apareça verbatim no roster; as três saídas restantes violam check 2, o papel de coordenador de `:8`, ou devolvem ao usuário um pedido com comando próprio — [report](2026-11-07/04-agentes-e-skills.md) — 🟢 **Resolved:** 2026-11-14 — resolvido por `827b1a9`, que adicionou `software-architect` ao § Agent Roster de `skills/architecture/orchestration/SKILL.md:131`; o achado-pai segue aberto
- `ref-size-limits-and-ci-lint-comments-state-stale-agent-command-counts` — **LOW-MEDIUM** — alvo: `helpers/size-limits.sh` — `:36` justifica `AGENT_LIMIT=211` falando de "all 17 agents" e `.github/scripts/ci/01-lint.sh:87-88,92-93` registra "11 of 17 agents exceed" ao lado de "17/17 agents, 25/25 commands, 138/138 skills"; medido: **19 agentes, 42 comandos, 163 skills**. O bloco de `:30-45` é a regra de governança do teto ("Raise this ONLY when…"), decidida sobre números errados; nenhum gate os valida — [report](2026-11-07/04-agentes-e-skills.md)

### Economia de Tokens (`token-*`) — 3

- `token-project-context-untrusted-table-duplicated-headerless-19-agents` — **MEDIUM-HIGH** — alvo: `skills/shared/project-context/SKILL.md` — a tabela § Untrusted Content aparece duas vezes: a canônica em `:299-309` e uma segunda em `:311-318` com separador órfão (`-----------|------------|` sem cabeçalho, renderiza como texto) e redação anterior, já divergente — a nova cobre texto oculto/codificado, relay de § Open Decisions, memória e as faixas de IP; a velha não. Introduzida neste delta, num arquivo carregado por **19 de 19 agentes**; nenhum gate pega (371 linhas, bem sob o `SKILL_LIMIT=500`), e é uma tabela de segurança — corte de 1.000 B × 19 spawns por rodada — [report](2026-11-07/05-economia-tokens.md)
- `token-branch-overlap-hook-forks-python-and-reparses-cache-per-path` — **MEDIUM** — alvo: `scripts/hooks/post-tool-use/04-branch-overlap.sh` — o cabeçalho `:10-12` declara "python is forked once" e o laço `:77-80` forka até 8 vezes (um por caminho), cada fork re-lendo e re-parseando o cache inteiro dentro de `match()` (`branch_overlap.py:345`) mais 2 `git` por caminho (`:330-337`); medido 25 ms por fork, logo um `apply_patch` de 5 arquivos paga 5 forks + 5 parses + 10 gits (≈125 ms) contra 1 + 1 + 2, em todo PostToolUse de edição — [report](2026-11-07/05-economia-tokens.md)
- `token-language-hook-restates-370-char-policy-on-every-prompt-uncapped` — **MEDIUM** — alvo: `scripts/hooks/user-prompt-submit/04-language.sh` — `:32` reemite **370 caracteres** (≈90 tokens) de política de idioma e lista de exceções em **todo** prompt, sem marcador de sessão (`grep -c "warn-once\|context-shown"` → 0) embora o irmão `05-recall.sh:85-86` já use `.context-shown-<session>` e `lib/warn-once.sh` exponha o helper; é 31% do orçamento inteiro do canal vizinho de hints (`context-hints.sh:29-30`, 1.200 chars) entregue por fora dele, e o caminho caro é o default (`preferences-defaults.json:2` → `pt-BR`): ~3.600 tokens numa sessão de 40 prompts — [report](2026-11-07/05-economia-tokens.md)

### Descartados por duplicação — 51

- **Eixo A, 27 candidatos:** 15 na Porta 1 (literal: `devops-specialist` Docker/GitHub Actions ×2, `database-specialist` RLS e `psql $SUPABASE_DB_URL`, `security-specialist` CI/CD GitHub-only, `frontend-test-specialist` LCOV/jest/vitest, `backend-reviewer` linter configs, `mobile-developer` matriz de 5 runners, `product-analyst` sonda Docker, `frontend-developer` 8 frameworks na `description:`, `audit.md` Docker stack e Redis/CDN, `mobile.md` stacks, `software-architect.md:89`, `database-specialist` 12 engines) · 6 na Porta 3 · 2 na Porta 4 · 2 na Porta 5 · 2 por mérito após a Porta 2 (`up.md` auditado integral e limpo — `docker` ali é rótulo de classe definida em `local-environment/SKILL.md:32`; `backend-reviewer.md:170` rotaciona `.go/.php/.py/.rb/.ts` de propósito, hipótese já refutada no corpo de um fingerprint)
- `.claude/settings.json` do repo omite `SubagentStop` que `install.sh:834` injeta — Porta 3, 3 de 3 contra `flow-hook-events-only-pretooluse-and-stop`, cuja própria nota nomeia o evento; a Porta 4 não resgata porque o sub-escopo já está descrito
- Tabela de comandos do README lista 40 de 42 — Portas 3 e 5 contra `docs-sync-readme-command-table-omits-devteam-install-in-both-languages`. **Re-medição: de 34/35 para 40/42, e o segundo ausente é `down`**
- `README.pt-BR.md:285` linka `docs/agents.md` — Portas 3 e 5 contra `docs-sync-readme-ptbr-agents-link-points-to-english-doc`; âncora migrou de `:141` para `:285`
- A chave `gate_mode: warn` em `scripts/lib/auth-config.json:6` sem gate de CI — Porta 3, 3 de 3 contra `auto-release-workflow-has-no-guard-for-auth-config-placeholders`, **e premissa refutada**: `tests/test_auth_gate.py:186-188` fixa as três cópias e `03-python.sh:25` roda a suíte. Variante menor fora de escopo: `app/src/shared/accountRules.ts:38` é a quarta cópia, sem teste
- Ancorar `pip`/`react`/`express`/`nest`/`rspec` com `\b` no regex semente — Portas 1 e 4: registrado nos descartes de 2026-10-02; só a metade dos falsos **negativos** voltou, como `gov-seed-scan-regex-blind-…`
- `03g-index-lint.sh:17-23` forka `docs_root.py` acima do gate de `:31` enquanto `03f` testa `docs/` primeiro — Porta 3 contra `token-telemetry-consent-guard-reforks-python3-above-the-fast-path`
- `03e` e `03h` forkam ambos `new-adr.sh --dir` no mesmo Stop sem içar no dispatcher — Porta 3 contra a lista de hipóteses já refutadas de 2026-10-02
- O caminho codificado em `commands/sprint.md:22`, `docs/backlog/sprints/` tendo `doc-path.sh backlog-index` em `:8` — Porta 3 contra `flow-path-rewrites-move-docs-development-but-shipped-scripts-hardcode-it`
- Coluna `Tier` de `docs/agents.md:28`; `CLAUDE.md:137` com 8 coding agents contra 9 reais; `seo-specialist` fora do contrato — Porta 3, 3 de 3 contra `ref-docs-agents-md-tier-column-stale-…`, `docs-sync-claude-md-coding-agents-list-omits-seo-specialist` e `agent-seo-specialist-outside-coding-agent-contract`
- A skill `orchestration/SKILL.md` com 410 ln sem `references/` e `migration-v1-to-v2` 414 ln; roster de revisores em 8 casas — Porta 5, todos registrados e abertos
- Os comandos `install.md`/`symlinks.md` carregam `interaction-patterns` sem fazer pergunta; `orchestrate.md` + `orchestrator.md` carregam duas vezes; `release-qa.md:8` carrega `orchestration` inteira; `seo-specialist.md:31` roda `git log --oneline -10`; `backlog-template` 334 ln; 35 sítios leem `preferences.json` inteiro; third-party skills inflando o índice — Portas 2/3/4 contra 7 fingerprints abertos. **Re-medições: `interaction-patterns` em 58 carregadores; a persona `orchestrator` soma 1.568 linhas / 95.309 B de carga eager antes de qualquer roteamento**
- O gate de supervisão reemitir o relatório inteiro do agente — **descartado no mérito**: em Claude Code só a última mensagem do sub-agente chega ao pai, então é o mínimo que o mecanismo de block permite, e não há número de frequência para quantificar sem inventar volume
- A hipótese de que `scripts/install.sh` não injetaria `PostToolUseFailure` no upgrade — **premissa refutada**: `install.sh:879-907` tem bloco Python dedicado, coberto por `tests/test_tasks.py:1420`
- **Cross-eixo, 2 pares fundidos (3 de 3 em ambos):** o comentário "17 agents" de `size-limits.sh:36` (Eixo B ↔ D, mantido o do Eixo D por ser estritamente mais amplo) e os forks por caminho de `04-branch-overlap.sh` (Eixo C ↔ E, mantido o do Eixo E por quantificar; a contradição do cabeçalho foi incorporada)

## 2026-11-14 — Auditoria guardiã (verificação + 5 eixos)

Pass guardião contra o **menor delta desde 2026-09-18** (16 commits, 86 arquivos desde `5133c8c`) e
o primeiro working tree **limpo** em três passes. Fase 1: **75 de 151 (49,7%)** → 57 ✅ · 13 🟡 · 5 🔴
(**76,0% confirmado, 0% reaberto novo** — quarto pass consecutivo em zero). Fase 1b: **140 de 140**
→ **0,71% de mortalidade** (1 🟢), com 36 dos 140 alvos abertos tocados pelo delta e os 36 seguindo
reproduzindo, e **46 fingerprints abertos medindo pior — recorde do banco**. Eixo A: nenhuma
violação na varredura semente obrigatória (130 hits → 49 candidatos → 0), quinto zero em seis
passes. 115 candidatos levantados → **17 registrados**, 98 descartados, **1 par fundido cross-eixo**
(D ↔ E). Ver [o relatório do pass](2026-11-14/index.md) para método, placar e descartados.

> **Achado principal:** `helpers/archive-index.sh` faz append no arquivo morto antes de reescrever
> `_index.md`, sem rollback — uma falha no `mv` final deixa 32 slugs duplicados e derruba
> `check-fingerprint-uniqueness.sh` em todo `Stop`. Reproduzido duas vezes durante este pass.

### Agnosticismo de stack (`flow-*`) — 1

- `flow-pr-md-pr-creation-github-only-while-review-md-is-platform-neutral` — **MEDIUM-HIGH** — alvo: `commands/pr.md` — O comportamento central do comando (resolver a base em `:30` via `gh repo view`, achar o template só em `.github/PULL_REQUEST_TEMPLATE.md` em `:65`, criar o PR em `:97,104,108` só via `gh pr create`) é GitHub-only sem caminho alternativo nem degradação nas 122 linhas, enquanto `commands/review.md:21,28` lê MR de GitLab/Bitbucket e `skills/shared/pr-review/SKILL.md:138-144` carrega a tabela canônica de 3 plataformas que `CLAUDE.md:225` manda usar — [report](2026-11-14/01-agnosticismo-de-stack.md)

### Referências e consistência (`ref-*`, `docs-sync-*`) — 5

- `docs-sync-install-opencode-claims-22-command-keys-while-renderer-emits-42` — **HIGH** — alvo: `docs/install-opencode.md` — `:13` promete "deep-merges 22 `/devteam:<name>` command keys" enquanto `render_provider.py:1087` itera `commands/*.md` sem filtro e emite 1 chave por arquivo (42); `install-opencode.sh:270-271` imprime o número real na tela do usuário, a página é o destino do README nos dois idiomas (`README.md:67`) e nenhum gate confere contagens de saída de instalador contra os docs — [report](2026-11-14/02-referencias-e-consistencia.md) — 📊 **Mediu pior em 2026-12-05:** `ls commands/*.md` → **54** (e `scripts/lib/commands.json` tem 54 chaves, paridade exata), contra as 22 que `docs/install-opencode.md:13` promete: a lacuna foi de 20 para **32**
- `ref-mobile-command-findings-gate-spawns-nonexistent-test-specialist-agent` — **MEDIUM-HIGH** — alvo: `commands/mobile.md` — `:78` e `:80` mandam spawnar "the appropriate `test-specialist` … via Task tool" (idem nas descrições do `AskUserQuestion` em `:67`/`:69`); `agents/test-specialist.md` não existe e o próprio arquivo resolve o nome certo em `:12,28,29`, contra `orchestration/SKILL.md:178-183` ("An unknown type makes the spawn fail") e contra os três comandos irmãos, que nomeiam o agente real nas mesmas linhas — [report](2026-11-14/02-referencias-e-consistencia.md)
- `docs-sync-commands-md-security-row-omits-full-audit-mode-spawns` — **MEDIUM** — alvo: `CLAUDE-md/commands.md` — `:33` descreve `/devteam:security` como "security-specialist + software-architect" enquanto `commands/security.md:26` adicionou neste delta o FULL AUDIT MODE, em que a conversa principal é o *parent* e spawna N `security-specialist` sob orçamento aprovado e nenhum `software-architect`; a tabela registra modo e sequência para `/devteam:sprint`, `/devteam:spec`, `/devteam:orchestrate` e `/devteam:review` e é a casa declarada por `CLAUDE.md:274` — [report](2026-11-14/02-referencias-e-consistencia.md)
- `ref-wiki-keychain-entry-adr-0010-link-wrong-depth-and-nonexistent-filename` — **LOW-MEDIUM** — alvo: `docs/wiki/security/macOS-keychain-add-generic-password-double-entry.md` — `:65` linka `../docs/development/adrs/0010-credential-references-and-the-secret-backend-cascade.md`: profundidade errada a partir de `docs/wiki/security/` (as irmãs usam `../../development/adrs/…`) e nome que nunca existiu (o real é `0010-credential-values-in-the-os-keychain-with-non-secret-reference-files.md`); único link markdown quebrado nos 201 arquivos de doc, e `index-lint` não abre links dentro de entradas — [report](2026-11-14/02-referencias-e-consistencia.md)
- `ref-checks-list-points-at-docs-sync-core-rules-section-that-does-not-exist` — **LOW-MEDIUM** — alvo: `skills/shared/setup-health-check/references/checks-list.md` — `:762` roteia o auto-fix de `last-updated` para `docs-sync/SKILL.md` § Core Rules; os 6 headings desse arquivo não incluem `Core Rules` (a regra está em `:21`, linha de tabela de `## Token Economy Rules`), enquanto `## Core Rules` existe em `output-format/SKILL.md:41` — outro assunto; é a única das 14 âncoras `§` suspeitas que não é falso positivo — [report](2026-11-14/02-referencias-e-consistencia.md)

### Fluxos, comandos e automação (`flow-*`, `auto-*`) — 5

- `auto-archive-index-appends-archive-before-index-rewrite-no-rollback` — **HIGH** — alvo: `helpers/archive-index.sh` — `:145-146` faz append das seções no arquivo morto 16 linhas antes do `mv` de `:162` que reescreve `_index.md`, sem rollback e sob `set -euo pipefail`; reproduzido em clone de `c6398e5`: com o `mv` negado o script **sai 1** (contra `:27`, "Exit 0 always … non-destructive", premissa que `99b-archive-index.sh:45-46` repete para engolir o erro), o arquivo morto vai de 196 a 320 linhas, `_index.md` fica intacto e `check-fingerprint-uniqueness.sh` passa a sair 1 com **32 slugs duplicados** — então `03b-fingerprint-uniqueness.sh:45` sai 2 em todo `Stop` e `01-lint.sh:85` fica vermelho como `blocking`, e `03b` corre antes de `99b` na ordem lexicográfica de `stop.sh:64` — [report](2026-11-14/03-fluxos-e-comandos.md) — 📍 **Re-medido em 2026-11-21 (3ª reprodução, agora com o modo de falha nomeado):** a rotação foi executada sem `--dry-run` por instrução do prompt e falhou exatamente como previsto — `mv: inter-device move failed: '…/devteam-archive.XXXX/keep.trimmed' to '…/docs/reports/_index.md'; **unable to remove target: Operation not permitted**`. O `mv` de `:162` é **entre dispositivos** (`$WORK` fica em tmp da sessão, o alvo no repositório), logo não é rename atômico: é copy + unlink do alvo, e qualquer ambiente sem permissão de unlink no diretório do repositório (sandbox, FS montado read-delete, ACL) o quebra. O append de `:145-146` já havia sucedido, deixando **37 slugs duplicados** (eram 32 em 2026-11-14 porque a seção rotacionada agora é a de 2026-08-21, com 37 entradas) e `check-fingerprint-uniqueness.sh` vermelho em todo `Stop`. O script sai **1**, mas sem desfazer nada. Estado restaurado de snapshot neste pass
- `flow-assumptions-lists-absent-from-the-verbatim-spawn-closing-line` — **MEDIUM-HIGH** — alvo: `skills/architecture/orchestration/SKILL.md` — `:295-298` exige as listas `Assumptions`/`Answered from` no relatório, mas o bloco que `:300-306` declara obrigatório **verbatim como linha de fechamento** não as menciona e `:315-316` manda replicá-lo em todo comando: 26 `commands/*.md` carregam a frase e **1** pede as listas (`sprint.md:72,83,96`), enquanto o `<HARD-GATE>` de `spec-gate:127-134` aceita `Assumptions` como resolução válida nos 4 agentes de código e 10 comandos e `interaction-patterns:52` nomeia a exibição dessas listas como a única salvaguarda; `tests/test_documented_answer_first.py:104-107` só olha `sprint.md` — [report](2026-11-14/03-fluxos-e-comandos.md)
- `auto-third-party-sync-hashes-the-git-index-not-the-extracted-tree` — **MEDIUM-HIGH** — alvo: `helpers/third-party-skills.py` — `:50-60` deriva o bit de execução de `git ls-files -s` (índice, só arquivos rastreados) e `:220` grava o hash sete linhas depois do `os.replace` de `:213`, quando a árvore extraída ainda não está indexada; reproduzido: `security-audit` (2 arquivos em `100755`) tem `c713eab6…` gravado e POSIX e `611e5837…` no estado exato em que `:220` corre no Windows — o valor de referência da ADR-0047 deixa de descrever a árvore, e `tests/test_third_party_skills.py:249-255` faz `git add` antes de hashear, cobrindo só o caso rastreado — [report](2026-11-14/03-fluxos-e-comandos.md)
- `flow-ask-rather-than-assume-stale-in-five-implementation-commands` — **MEDIUM** — alvo: `commands/backend.md` — `:10` (idêntico em `frontend.md:10`, `fullstack.md:10`, `mobile.md:10`; variante em `fix.md:12`) manda "asks rather than assumes when something isn't covered", regra que `spec-gate/SKILL.md:115-118` substituiu neste delta por "resolve it per § Documented Answer First … Stop and ask only when that section's result table says so"; `tests/test_documented_answer_first.py:88-92` blinda a frase nova na skill e nenhum teste olha os cinco corpos — [report](2026-11-14/03-fluxos-e-comandos.md)
- `flow-security-full-audit-branches-on-a-skill-the-command-never-loads` — **MEDIUM** — alvo: `commands/security.md` — `:26` ramifica para o workflow completo "when $ARGUMENTS matches the Full audit row of `skills/security/third-party-security-skills/SKILL.md` § Routing", mas a lista de carga de `:6` traz só `current-context` e `interaction-patterns` e o único `Load` dessa skill está em `agents/security-specialist.md:52` — do lado errado da fronteira do Task tool, já que em FULL AUDIT MODE o pai é a conversa principal; ficam fora de contexto a desambiguação de `SKILL.md:19`, a aprovação de perfil/budget de `:41`, o diretório de saída fora do projeto e o sandbox, num comando `plan_gate: "required"` — [report](2026-11-14/03-fluxos-e-comandos.md)

### Agentes e skills (`agent-*`, `skill-*`) — 4

- `skill-third-party-security-full-audit-approval-not-emitted-as-plan-approved` — **MEDIUM-HIGH** — alvo: `skills/security/third-party-security-skills/SKILL.md` — O § Full Audit Mode (`:41`) manda aprovar perfil e orçamento com `AskUserQuestion` mas nunca emite `PLAN_APPROVED:`; `commands/security.md:26` improvisa o repasse em prosa ("say so in each spawn prompt") três commits depois de `8e5b737` ter feito do token a única isenção que `plan-mode:30` reconhece, enquanto `security.md:23` manda cada agente spawnado apresentar plano e esperar aprovação — terceiro emissor contra os dois que a ADR-0064:30 declara, e `tests/test_documented_answer_first.py:110` só cobre `commands/sprint.md` — [report](2026-11-14/04-agentes-e-skills.md)
- `skill-three-third-party-bridges-triplicate-provider-path-table-no-home` — **MEDIUM** — alvo: `skills/security/third-party-security-skills/SKILL.md` — A tabela § Locating a skill, o parágrafo de vendorização e a frase "Load a third-party skill in addition to them, never instead of them" estão idênticos nas três pontes (`design:8,10,29-33` · `writing:8,10,45-49` · `security:8,10,63-67`, a terceira cópia nova em `d506595`), com uma quarta cópia dos caminhos em `tests/test_third_party_skills.py:32-36` e um teste (`:65-70`) que **exige** a triplicação; só `design:27` carrega o *why* — [report](2026-11-14/04-agentes-e-skills.md)
- `skill-security-output-template-has-no-home-for-needs-validation-records` — **MEDIUM** — alvo: `skills/security/security-checklist/references/output-template.md` — A ponte (`:25`) estaciona os registros `needs_validation` no fim do Executive Summary, que o template fixa em "2-3 sentences" sob "Fill this exact structure" (`:3,8-9`); é o estado mais provável em Guidance Mode (nada executa), e um review só com eles omite Critical/High/Medium e chega a um `### Recommendation` SHIP/DO NOT SHIP sem valor aplicável — o upstream tem casa própria (`VALIDATION-AND-REPORTING.md:180`) — [report](2026-11-14/04-agentes-e-skills.md)
- `agent-devops-specialist-cites-output-format-section-without-loading-skill` — **LOW-MEDIUM** — alvo: `agents/devops-specialist.md` — `:165` manda abrir o relatório de entrega com o heading de `output-format` § Delivery Confirmation Heading e é a única menção à skill no arquivo, sem nenhum `Load`; os outros 8 agentes que a citam a carregam com verbo explícito (`security-specialist.md:129`), e a tabela de headings mais seus 6 qualificadores (`output-format:27-39`) só existem lá — `tests/test_planning_routing.py:163` exige o ponteiro, nada exige o load — [report](2026-11-14/04-agentes-e-skills.md)

### Economia de tokens (`token-*`) — 2

- `token-security-audit-guidance-row-loads-13-8kb-full-audit-only-plus-phase-file` — **MEDIUM** — alvo: `skills/security/third-party-security-skills/SKILL.md` — A linha Guidance da tabela § Routing (`:16`) escopa os companions ("only the companion files the task touches") mas carrega `SKILL.md` inteiro e nomeia `VALIDATION-AND-REPORTING.md`: de 22.026 B / 192 linhas, `:44-134` + `:168-179` são **13.832 B / 103 linhas (62,8%)** que o upstream marca como válidas só em full audit e que § Guidance Mode `:24` proíbe usar, mais 17.843 B cujos nove headings são todos Fases 3–6 e cujo único parágrafo útil é coberto por § Core principles já lido — 31.205 B (~7.800 tokens) de contexto morto por spawn, numa cadeia alcançada por 6 comandos. **Fundido cross-eixo** com o candidato `skill-third-party-security-guidance-row-loads-full-audit-only-reporting-file` do Eixo D (3 de 3 atributos), que acrescenta que o ponteiro **nomeia o arquivo errado** — [report](2026-11-14/05-economia-tokens.md)
- `token-promotion-procedure-tripled-while-wrapper-declares-nothing-is-promoted` — **MEDIUM** — alvo: `skills/third-party/security-audit/HUNTING.md` — O procedimento de promotion de 11 passos existe em três cópias idênticas no mesmo diretório (`SKILL.md:68-81` 1.979 B, `HUNTING.md:99-136` 2.267 B, `VALIDATION-AND-REPORTING.md:48-85` 2.251 B = 6.497 B), declaradas como desenho em `SKILL.md:82`, e `HUNTING.md:20,:99` + `VALIDATION:48` exigem o bloco verbatim em **todo** prompt de hunter e verifier — enquanto o roteador do framework já estabelece que nada é promovido (`third-party-security-skills/SKILL.md:44`) e que o agente spawnado não escreve arquivo algum (`:42`), e o próprio bloco se autodeclara inerte para o destinatário (`HUNTING.md:103`); uma rodada `standard` de 8 unidades + 8 candidatos emite 36.144 B (~9.000 tokens) de prompt para um procedimento que nunca corre — [report](2026-11-14/05-economia-tokens.md)

### Descartados por duplicação

98 candidatos descartados de 115 levantados. A lista completa, candidato por candidato e com a porta
de cada um, está no fim de cada arquivo de eixo; o resumo por eixo e o par fundido cross-eixo
(D ↔ E) estão em [`2026-11-14/index.md`](2026-11-14/index.md) § Descartados por duplicação.
Destaque de método: **16 candidatos morreram por premissa refutada pela evidência própria** — a
cadeia que parecia quebrada fechava por um arquivo que o candidato não tinha lido.

## 2026-11-21 — Auditoria guardiã (verificação + 5 eixos)

Baseline `HEAD` = `17bfb26` · baseline anterior `c6398e5` · delta de **14 commits e 271 arquivos**,
dos quais **190 são guias do skill vendorizado** `modern-web-guidance` — superfície autoral de **55
arquivos**. Fase 1: **22 de 22 verificados (100%, conjunto verificável abaixo do limiar de 60)** →
16 ✅ · 5 🟡 · 1 🔴 (**72,7% confirmado, 4,5% reaberto novo** — quebra 4 passes consecutivos em 0%).
Fase 1b: **123 de 123 (100%)** → **0% de mortalidade**, com 19 dos 123 alvos tocados pelo delta e os
19 reproduzindo. **4 achados originais.** Ver [o relatório do pass](2026-11-21/index.md).

### Referências e Consistência (`auto-*`, `docs-sync-*`) — 2

- `auto-canonical-facts-scans-vendored-third-party-trees-with-no-legal-fix` — **MEDIUM-HIGH** — alvo: `helpers/canonical-facts.json` — `:3-8` põe `"skills"` em `paths` e `canonical-facts.py:60` varre com `rglob("*.md")` sem exclusão, alcançando **285 arquivos sob `skills/third-party/`**; o gate é bloqueante (`01-lint.sh:74`) e nenhuma das duas correções é legal — editar viola ADR-0047 e `CLAUDE.md:164` e quebra o hash de `third-party-skills.py:246`, alargar um `allow` enfraquece o tripwire na árvore inteira; `6fbf868` resolveu o caso idêntico do gitleaks com exclusão por caminho, que este gate não tem — [report](2026-11-21/02-referencias-e-consistencia.md)
- `docs-sync-aeo-geo-implementation-plan-status-says-uncommitted-at-head` — **LOW-MEDIUM** — alvo: `docs/development/aeo-geo/implementation-plan.md` — `:5` diz "alterações não commitadas aguardando revisão" sobre o trabalho que `db2f240` (2026-11-17) commitou, incluindo o próprio arquivo; o `adr-draft.md:3` do mesmo diretório aplica a convenção correta — [report](2026-11-21/02-referencias-e-consistencia.md)

### Agentes e Skills (`agent-*`) — 1

- `agent-product-analyst-briefing-load-nested-under-backlog-output-gate` — **MEDIUM-HIGH** — alvo: `agents/product-analyst.md` — `:32` é um parágrafo único cujo gate é "only when you are about to produce backlog output" e cuja última frase manda carregar `client-briefing` e escrever o doc; escrever o `client-briefing` não é backlog output (`skills/shared/doc-flow/SKILL.md:78`: "sit outside the per-product chain"), e `grep -in 'briefing' agents/product-analyst.md` devolve só essa linha — o fluxo só funciona porque `commands/brief.md:34` restata a instrução de fora, violando Canonical Rule Homes; causa provável: o arquivo está em exatamente 211 linhas, o `AGENT_LIMIT` de `size-limits.sh:44` — [report](2026-11-21/04-agentes-e-skills.md)

### Economia de Tokens (`token-*`) — 1

- `token-seo-detection-signals-costs-25kb-skill-load-at-three-spawn-gates` — **MEDIUM** — alvo: `skills/design/seo-optimization/SKILL.md` — três portas de decisão de spawn (`skills/shared/spawn-classifier/SKILL.md:39`, `commands/frontend.md:23`, `agents/product-analyst.md:57`) carregam as 273 linhas / **25.107 bytes** da skill para consultar `## Detection Signals` (`:36-49`, **1.168 bytes**): 95,3% descartado por consulta, em dois fluxos de alta frequência; a skill foi construída em volta da carga condicional (`## Conditional References` de `:12-35`, 17 referências somando 108.183 bytes) e a seção mais consultada é a única fora desse padrão — [report](2026-11-21/05-economia-tokens.md)

### Agnosticismo de Stack e Fluxos — 0

Eixo A: **nenhum achado original** (130 hits → 14 candidatos → 0 violações; sexto zero em sete
passes). Eixo C: **nenhum achado original** — cinco sondagens sobre o comando, o hook e as chaves de
doc novos do delta, cinco premissas refutadas.

## 2026-11-28 — Auditoria guardiã (verificação + 5 eixos)

Pass com delta autoral de 65 commits (cinco comandos novos de briefing/design, três skills novas,
empacotamento Windows, cinco releases do app) e **nenhuma correção sobre o banco**: 22 dos 93 alvos
abertos foram tocados e os 22 seguem reproduzindo. O conjunto verificável caiu de 22 para 7 pela
rotação do índice, não pela execução — as marcas ✅ de 2026-08 saíram para o arquivo morto, que a
Fase 0 não lê. Os três achados originais vêm todos de um mesmo tema estrutural que nenhum pass
anterior havia atacado por este ângulo: **o plan gate e o contrato de spawn não têm casa canônica**,
e as duas superfícies que deveriam defendê-los (a allowlist de `agent-lint.sh` e a seção de exceção
de `CLAUDE-md/commands.md`) divergem entre si. Eixos A e B fecharam com zero achados originais —
resultado válido pela regra 2, reportado como tal. Ver [o relatório do pass](2026-11-28/index.md)
para método, cobertura e descartes.

### Fluxos e comandos (`flow-*`) — 1

- `flow-plan-mode-exempt-list-diverges-from-documented-plan-gate-exceptions` — **MEDIUM-HIGH** — alvo: `helpers/agent-lint.sh` — `:373` isenta sete comandos do gate de plan-mode por allowlist hardcoded (`PLAN_MODE_COMMAND_EXEMPT="architect review commit learn explain rule pr"`), e `:384-389` só exige `skills/shared/plan-mode/SKILL.md` nos não isentos; `CLAUDE-md/commands.md:66` declara que apenas `/devteam:review` e `/devteam:explain` têm corpo sem passo de plan gate, de modo que cinco isenções (`architect`, `commit`, `learn`, `rule`, `pr`) não constam de nenhuma das duas afirmações do documento — e `architect` está declarado `plan_gate: "required"` em `commands.json:26` com 52 linhas e **zero** menções a plano, apresentando-o só porque `software-architect` carrega a skill por conta própria; nada cruza a lista do lint com a exceção publicada. **Refina:** `auto-commands-json-plan-gate-field-has-no-consumer-and-no-validator-architect-declared-required-but-body-carries-no-plan-step` (o pai afirma que o campo não tem validador; a metade está refutada — o validador existe e roda blocking, e é satisfeito por uma allowlist que nenhuma superfície documenta) — [report](2026-11-28/03-fluxos-e-comandos.md)

### Agentes e skills (`flow-*`) — 1

- `flow-plan-gate-block-22-commands-eight-variants-no-canonical-home` — **MEDIUM-HIGH** — alvo: `commands/plan.md` — o bloco `**PLAN GATE — mandatory for every spawned agent:**` está em **22 dos 47** comandos, somando **13.561 bytes** em **oito textos distintos**; a variante de `plan.md` (747 B, `:58`) carrega o relay da aprovação por sub-agente (§ Sub-agent Question Relay) e a equivalência com o gate de saída de estágio do layout gated, e a variante dos 15 comandos de execução (578 B — `backend`, `frontend`, `mobile`, `fix`, `dba`, `devops`, `docs`, `qa`, `seo`, `tester`, `design`, `brand`, `brief`, `design-system`, `layout`) termina a frase antes das duas cláusulas — exatamente os comandos que spawnam sub-agentes para escrever arquivos; `adr` tem 438 B, `security` 1.020 B, e `agent-lint.sh:384` só testa se o arquivo *menciona* a skill, nunca o conteúdo do bloco, de modo que cada comando novo nasce copiando a variante incompleta — [report](2026-11-28/04-agentes-e-skills.md)

### Economia de tokens (`token-*`) — 1

- `token-run-banner-sentence-verbatim-in-30-commands-11-5kb` — **MEDIUM** — alvo: `skills/architecture/orchestration/SKILL.md` — a frase de **384 B** que fecha todo prompt de spawn existe como blockquote canônico em `:303-304`, sob § Spawn Integrity check 3 (`:185`), e está copiada verbatim em **30 dos 47** comandos — **11.520 B / ~2.900 tokens** pagos a cada invocação, e duas vezes nos quatro pares que rodam o fluxo de outro comando (`sync-rules`→`rule`, `merge`→`learn`, `update`→`health-check`, `briefing`→`plan`); dos 30, 8 citam a skill em prosa e **nenhum a carrega**, então a cópia é hoje a única via pela qual o contrato de banner chega ao sub-agente. **Refina:** `skill-orchestration-spawn-integrity-unreachable-from-devteam-commands` (o pai mede a ausência de alcance — zero dos 34 comandos carregando a skill; este mede o alcance que existe e o preço: um dos cinco checks já alcança 30 superfícies, por cópia) — [report](2026-11-28/05-economia-tokens.md)

### Agnosticismo de stack e referências — 0

Eixo A: **nenhum achado original** (129 hits → 13 candidatos → 0 violações; **7º zero em 8
passes**). Dos 13 candidatos, 5 morreram na Porta 5, 3 nas Portas 1/3 e 5 não foram promovidos por
não estarem sob seção de comportamento. A varredura complementar nos cinco comandos novos do delta,
com um padrão de 26 plataformas e ferramentas fora da lista semente, devolveu **zero hits**.
Eixo B: **nenhum achado original** — 174 de 174 referências de skill resolvem no `HEAD`, os quatro
helpers (`orphan-skill-scan`, `orphan-template-scan`, `agent-lint`, `size-limits`) fecham limpos, e
as duas divergências de tabela de comando (READMEs sem `install` e `down`) já estão abertas.

### Descartados por duplicação

**18 candidatos avaliados, 15 descartados, 3 registrados.**

**Porta 1 (literal), 1:** `agents/frontend-test-specialist.md:144-156` SonarQube/jest/vitest →
`agent-frontend-test-specialist-sonarqube-coverage-block-hardcodes-jest-vitest-commands-and-sonar-javascript-key-while-backend-twin-was-delegated`.

**Porta 3 (semântica), 4:** `commands/audit.md:48` Docker sem gate →
`flow-audit-step2-unconditional-docker-stack-ignores-isolate-pref-compose-gate` ·
`commands/audit.md:118,120` Redis/CDN/Docker no prompt de spawn →
`flow-audit-command-devops-analysis-prompt-names-redis-cdn-docker-inside-spawn-instruction` ·
`render_provider.py:87-95` `apply_path_rewrites` sobre mapas sempre vazios →
`flow-path-rewrites-move-docs-development-but-shipped-scripts-hardcode-it` ·
`interaction-patterns` carregada pelos 5 comandos novos (24→29) →
`token-interaction-patterns-209-lines-loaded-unconditionally-by-24-commands-and-2-agents-while-only-38-lines-are-the-rule-and-159-are-json-examples-and-recurring-patterns`.

**Porta 5 (estado — já no conjunto aberto), 10:** `devops-specialist.md:46-56` Docker primário ·
`devops-specialist.md:134` checklist Docker sem condicional · `database-specialist.md:83` RLS ·
`frontend-developer.md:3` frameworks na frontmatter · `mobile-developer.md:152` matriz de 5 runners ·
`product-analyst.md:164-171` gate Docker + sonda inline · `CLAUDE-md/preferences.md:48` registro de
espelhos errado nos dois sentidos · READMEs sem `install`/`down` · `CLAUDE-md/commands.md:38` linha
de `/devteam:security` · `seo-optimization/SKILL.md` 25.107 B em três gates de spawn.

**Não promovidos (não estão sob seção de comportamento, ou delegam corretamente), 5:**
`frontend-developer.md:91` (`e.g.` ilustrativo, e `:96` enuncia a regra de forma agnóstica) ·
`commands/up.md:2-3` (`docker`/`local` são nomes de modo definidos em § Discovery Order) ·
`commands/mobile.md:21,28` (roteamento por stack detectada; `skills/mobile/*` é exceção por design) ·
`commands/devops.md:2,14` (frontmatter e linha de roster) · `commands/briefing.md` (delega o plan
gate a `/devteam:plan` nomeando a skill, satisfazendo o lint pelo caminho correto).

**7 premissas refutadas pela evidência própria:** `commands/briefing.md:16` → `commands/plan.md`
resolve (`commands` está em `KEEP_ROOT`, `scripts/install.sh:400`, e oito comandos usam a mesma
convenção) · a chave `design-system` existe em `doc-layouts.json`, distinta de `design-system-full` ·
o "Design Mode" que `brand`/`design-system`/`layout` invocam existe em
`agents/ui-ux-designer.md:72,76,89` · `commands/audit.md` não foi tocado desde `17bfb26` · `docker`
em `up`/`down` é nome de modo, não acoplamento · nenhum comando ou skill novo do delta ficou fora de
uma superfície de registro · as varreduras do disco e do `HEAD` dão as mesmas 129 ocorrências.

## 2026-12-05 — Auditoria guardiã (verificação + 5 eixos)

Baseline `94e3261` · baseline anterior `efcce59` · delta de **613 commits e 1.349 arquivos** — o
maior por contagem de arquivos na história do banco. **Árvore rastreada limpa** (1ª vez em 3 passes),
evidência lida do disco. Fase 1: **7 de 7 (100%)**, sem amostragem → 5 ✅ · 2 🟡 · **0 🔴
(71,4% confirmado, 0% reaberto novo** — 3º pass em zero); nota de método de 2026-10-17 aplicada às 7,
e **1 das 3 🟡 herdadas fechou** (`install.sh` `BASH_SOURCE`, por `0c20259`). Fase 1b: **94 de 94
(100%)** → **1,06% de mortalidade** (1 ⚰️, 0 🟢), e o zero de 🟢 não é imobilidade: **47 dos 94
alvos abertos (50%) foram tocados pelo delta e os 47 seguem reproduzindo**. **11 fingerprints
abertos mediram pior**, dois em ordem de grandeza (wiki index 13.715 → **48.335 B**, 3,52×; cópia
instalada 58/664 → **290 divergências e 150 arquivos de `scripts/` sem contrapartida**) e 5
re-ancorados. Eixo A: **nenhum achado original** (131 hits → 6 candidatos → 0 violações; **8º zero em
9 passes**), com a medição de que **15 dos 131 hits são ruído lexical** (`pipeline`→`pip` ×9,
`perspective`→`rspec` ×2, `reactive`→`react` ×2, `honest`, `expressed`/`expressions`, `flaws`→`aws`).
Eixo B: **nenhum achado original** (185 de 185 referências de skill resolvem; 4 helpers limpos).
Eixos D e E: **nenhum achado original**. 8 candidatos descartados e **11 premissas refutadas pela
evidência própria**. **Achado principal: a Fase 0 lê o preâmbulo do banco por offset fixo
(`sed -n '1,120p'`) e a legenda de status termina exatamente em `:120` — a linha da tabela
Estatísticas que este pass é obrigado a escrever a empurra para fora, e as primeiras definições a
sair são `✅`/`⚠️`/`↩️`/`🟢`/`(no marker)`, que constituem os conjuntos de exclusão e verificável da
própria Fase 0; `-->` subiu 109 → 120 em 12 passes e `sed` não avisa.**

### Fluxos, Comandos e Automação (`gov-*`) — 1

- `gov-phase0-index-read-window-fixed-at-120-while-preamble-grows-per-pass` — **HIGH** — alvo: `docs/reports/_prompt-auditoria.md`, `docs/reports/_index.md` — § FASE 0 fixa a janela em `sed -n '1,120p' docs/reports/_index.md` e no `HEAD` o bloco de legenda termina **exatamente em `:120`** (`sed -n '1,120p' … | tail -1` → `-->`), com zero folga; a posição do `-->` subiu 109 (`68cd420`) → 110 → 111 → 112 → 114 → 116 → 117 → 119 → **120** (`408853e`, `24a4321`) em 12 passes, ~1 linha/pass, e o motor é o próprio § Atualização do banco item 2 ("Atualize a tabela Estatísticas com a linha do dia"), cujas rows medem 1.999/1.893/1.784 B e ocupam 16.121 dos 20.685 B da janela; as primeiras linhas a sair são `✅ Executed`, `⚠️ Partial`, `↩️ Reverted`, `🟢 Resolved` e `(no marker)` — as definições dos conjuntos de exclusão e verificável —, `sed` não sinaliza truncagem no meio de um bloco — **confirmado dentro do próprio pass de 2026-12-05: depois de escrever a row desta tabela, `grep -n '^-->' docs/reports/_index.md` dá `121` e a Fase 0 já entrega um `<!-- … -->` sem fechamento; a legenda (`:114-118`) ainda cabe com 3-4 linhas de folga, e no ritmo de ~1 linha/pass a perda das definições começa em ~3 passes**, a rotação não toca o preâmbulo (`archive-index.sh` só move seções abaixo de `:106`; o arquivo caiu de 726 para 655 linhas e o `-->` ficou em 120) e nenhum gate compara a posição da legenda com o literal `120`; proposta: trocar o offset por âncora de conteúdo (`awk '/^## Registered Fingerprints/{exit}1'`, preferível a `sed -n '1,/^-->/p'`, que sem match imprime os 120.099 B inteiros) e mover a legenda para antes de `## Statistics` — [report](2026-12-05/03-fluxos-e-comandos.md)

### Descartados por duplicação — 8

**Porta 3 (semântica, 2+ de 3 atributos), 3** — todos contra o arquivo morto, que a Fase 0 não lê
mas as Portas 1 e 2 greparam: `devops-specialist` "Primary: Docker" + DoD que condiciona Terraform e
não Docker (`:128` enuncia "Never name a specific product as the answer", `:134-137` ungated,
`:144-145` gated) → `agent-devops-specialist-core-expertise-declares-primary-docker-and-done-checklist-gates-on-docker-terraform-contradicting-own-never-name-a-product-rule`,
**3 de 3 atributos** · `commands/audit.md:48` sobe stack Docker sem gate de compose, único dos 6
consumidores de worktree que não condiciona →
`flow-audit-step2-unconditional-docker-stack-ignores-isolate-pref-compose-gate` ·
`audit.md:118,120` nomeia Redis/CDN/Docker dentro de instrução de spawn →
`flow-audit-command-devops-analysis-prompt-names-redis-cdn-docker-inside-spawn-instruction`.

**Porta 5 (conjunto aberto), 3:** `product-analyst` gate Docker + sonda de compose inline
(`:164-171`) → `agent-product-analyst-step6-gates-isolated-infra-on-docker-and-inlines-compose-probe`
· `CLAUDE.md` em **613** linhas cruzando o aviso de 600 → medição já aberta (602 em 2026-11-21) ·
4 agentes em 210-211 contra `AGENT_LIMIT=211` → medição já aberta, e `frontend-developer`
211 → 210 é melhora.

**Portas 1 e 4, 1 — terceira rejeição:** ancorar `pip`/`react`/`express`/`nest`/`rspec` com `\b` no
regex semente, já descartado em 2026-10-02 e 2026-11-07 (`_index.md:490`). A medição fica no
relatório do Eixo A como calibração do denominador (~11,5% de ruído constante), não como achado.

**Fusão cross-eixo (Porta 3), 1:** o candidato do Eixo E — a Fase 0 paga **16.121 B de prosa da
tabela Estatísticas (78% da janela) por 606 B de legenda**, todo pass — foi fundido no achado HIGH
do Eixo C: mesmo alvo e remediação sobreposta (mover a legenda, ou dar teto à tabela, resolve as
duas). Eixo E fecha em zero.

**11 premissas refutadas pela evidência própria:** conjunto verificável = 8 → **7** (a oitava traz
"✅ Executed" na descrição, não na cauda de status; passes futuros devem classificar pela cauda) ·
`plugins/.DS_Store` rastreado e embarcado via `KEEP_ROOT` → gitignored (`.gitignore:3`), não
rastreado · `emil-design-eng/SKILL.md` 684 linhas passando pelo `SKILL_LIMIT=500` → exclusão
explícita e documentada em `size-limits.sh:66-67`, única skill acima de 500 e única excluída · os 6
hooks novos de autopilot órfãos → todos ligados (`stop.sh:62`, `session-start.sh:392`,
`hooks.py:70`, `.codex/hooks.json:117`, plugin opencode `:35`), ADR-0089, docs em 4 arquivos, 2
arquivos de teste · `98-autopilot-continue.sh` fora do `SUBSCRIPT_RE` → casa `^[0-9]{2}[a-z]?-…` ·
`model_pricing.py` embarcado sem versionamento → rastreado na fonte · `backend-reviewer.md:170`
acopla PHP no template de saída → o template rotaciona `.go`/`.php`/`.py`/`.rb` de propósito ·
`templates/SKILL.md` template ausente → artefato do regex, o caminho real é
`skills/shared/docs-templates/SKILL.md` · `database-specialist.md:83` acopla PostgreSQL →
produto como qualificador de um *tier*, decisão por escala, delegada a skill · 21 de 26 specs sem
`-contract.md` → por design (`spec-gate/SKILL.md:18`, "only when the gate fires") ·
`99a-plugins.sh` órfão após a remoção do graphify → genérico por design, "Names no plugin" (`:2-3`).
