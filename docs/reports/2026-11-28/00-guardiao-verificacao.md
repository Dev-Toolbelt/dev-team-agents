# Fase 1 — Modo Guardião · Fase 1b — Validade dos achados abertos

**Data:** 2026-11-28 · **Baseline:** `HEAD` = `efcce59` · **Baseline anterior:** `17bfb26`

> **Nota de árvore suja.** O working tree carregava **58 arquivos modificados e 9 não rastreados**
> durante todo o pass (1.555 inserções fora do `HEAD`), incluindo `scripts/install.sh`,
> `agents/frontend-test-specialist.md`, `CLAUDE-md/*` e o par `docs/reports/_index.md` +
> `_index-archive-2026-Q3.md` (uma rotação da seção de 2026-08-28 feita e não commitada). Toda
> evidência deste relatório foi lida de `git show HEAD:<path>` / `git grep … HEAD --`, não do disco.
>
> **Nota de método (2026-10-17), aplicada aos 7 itens.** O campo `alvo:` nomeia o arquivo que
> *descreve* o problema, não necessariamente o que foi corrigido. A janela de commit foi aberta
> contra o conjunto de arquivos que a remediação tocaria, não contra o `alvo:` isolado.

---

## Conjuntos da Fase 0

| Conjunto | Tamanho | Origem |
|---|---|---|
| Fingerprints vivos em `_index.md` | **105** | `grep -cE '^- \`[a-z]' docs/reports/_index.md` |
| Conjunto de exclusão (🟢 ⚰️ ↩️) | 4 | 3 🟢 + 1 ⚰️ |
| **Conjunto verificável (✅ + ⚠️)** | **7** | todos ✅ Executed de 2026-10-02; 3 deles já com anotação 🟡 |
| Conjunto aberto (sem marcador ou 🔴) | **93** | inclui 1 entrada 🔴 reaberta em 2026-10-10 |
| Alvos distintos no conjunto aberto | 76 | `alvo:` desdobrado; **76 de 76 existem no `HEAD`** |

**O conjunto verificável caiu de 22 para 7 em um pass.** A causa não é execução: é rotação. O
commit `e2acb36` ("chore(reports): move the 2026-08-21 audit block to the Q3 archive") e a rotação
não commitada da seção de 2026-08-28 levaram as seções antigas — e com elas suas marcas ✅ — para
`_index-archive-2026-Q3.md`, que a Fase 0 não lê. Nenhuma amostragem foi necessária (7 ≪ 60), e a
cobertura é **7 de 7 (100%)**.

**Delta desde `17bfb26`:** 65 commits, 130 arquivos, 6.003 inserções / 930 remoções. Concentração:
`docs/brand` (16), `app/src` (13), `scripts/lib` (12), `docs/reports` (9), `docs/development` (9),
`skills/shared` (8), `skills/mobile` (8), `commands/` (6), `agents/` (5).

---

## Fase 1 — Placar

| # | Fingerprint | Marca original | Verificada | Commit da janela |
|---|---|---|---|---|
| 1 | `ref-comments-policy-routing-table-points-to-sections-dir-not-references` | ✅ 2026-10-02 | ✅ **Feito** | `c19f060` |
| 2 | `docs-sync-preferences-mirror-registry-names-readmes-omits-docs-pair` | ✅ 2026-10-02 | ✅ **Feito** | `2b25259` / `82a5772` |
| 3 | `auto-stop-03c-reuse-lint-gates-on-csv-registry-while-harness-writes-md` | ✅ 2026-10-02 | ✅ **Feito** | `ddeaee6` |
| 4 | `flow-path-rewrites-move-docs-development-but-shipped-scripts-hardcode-it` | ✅ 2026-10-02 | ✅ **Feito** | `d958922` |
| 5 | `auto-install-sh-bash-source-fallback-resolves-to-cwd-and-sources-project-lib` | ✅ 2026-10-02 · 🟡 2026-11-07 | 🟡 **Parcialmente feito** | `88834b6` |
| 6 | `auto-ci-never-executes-install-sh-nor-new-adr-sh-only-shellcheck-gate` | ✅ 2026-10-02 · 🟡 2026-11-21 | 🟡 **Parcialmente feito** | `d131961` |
| 7 | `auto-github-actions-pinned-to-mutable-major-tags` | ✅ 2026-10-02 · 🟡 2026-11-21 | 🟡 **Parcialmente feito** | `2cdec4d` / `a4957f0` |

**4 ✅ · 3 🟡 · 0 🔴 — 57,1% confirmado, 0% reaberto novo.** As 3 divergências já carregavam
anotação de passes anteriores; **nenhuma marcação nova foi reaberta**. Os 57,1% são o pior placar
de confirmação do banco, e o motivo é aritmético, não de qualidade: a rotação deixou no conjunto
verificável justamente os 3 itens que já estavam anotados 🟡, de um total de 7.

---

## Fase 1 — Item a item

### 1. `ref-comments-policy-routing-table-points-to-sections-dir-not-references` → ✅ Feito

- **Janela:** `c19f060` (2026-10-02, "fix(agents): delegate worktree isolation to the shipped skill,
  load spec-gate in developer agents") tocou `skills/shared/comments-policy/SKILL.md`.
- **Evidência no `HEAD`:** `skills/shared/comments-policy/SKILL.md:108` —
  "`| Python files in scope | \`skills/shared/comments-policy/references/type-annotations.md\` |`";
  `:109` e `:110` idem para `aaa-pattern.md` e `anti-patterns.md`. Os três resolvem:
  `ls skills/shared/comments-policy/references/` → `aaa-pattern.md anti-patterns.md type-annotations.md`.
- **Reversão silenciosa:** nenhum commit posterior reverteu as três linhas.
- A tabela de `sections/` em `:93-96` permanece, e está correta: aponta para
  `generic.md`, `go.md`, `javascript-typescript.md`, `python.md`, que de fato vivem em `sections/`.

### 2. `docs-sync-preferences-mirror-registry-names-readmes-omits-docs-pair` → ✅ Feito

- **Janela:** 8 commits de 2026-10-02 tocaram `CLAUDE.md`, entre eles `2b25259` ("align ADR-0029
  SR-42/43 with the gate and trim the CLAUDE.md account section").
- **Evidência no `HEAD`:** `CLAUDE.md:309` — "`| \`docs/user-preferences.md\` /
  \`docs/user-preferences.pt-BR.md\` — schema block, key table and effects table | Documentation |`".
  O par entrou no registro; `:302` segue declarando
  `scripts/lib/preferences-defaults.json` como fonte única.
- **Observação, não achado novo:** o registro espelho *rival* em `CLAUDE-md/preferences.md:48`
  continua omitindo o par e inventando a "`README.md` worktree table". Isso é exatamente
  `docs-sync-preferences-retire-checklist-restates-mirror-list-omits-docs-pair-and-invents-readme-row`,
  já registrado e aberto — Porta 5 do Protocolo Anti-Duplicação.

### 3. `auto-stop-03c-reuse-lint-gates-on-csv-registry-while-harness-writes-md` → ✅ Feito

- **Janela:** `ddeaee6` (2026-10-02, "fix(hooks): let exit 2 win over SIGPIPE, scope the full-suite
  guard, retire stale worktree sessions") tocou `scripts/hooks/stop/03c-reuse-lint.sh`.
- **Evidência no `HEAD`:** `scripts/hooks/stop/03c-reuse-lint.sh:22` —
  "`REGISTRY_REL="docs/development/reuse-guidelines.md"`", e `:23-27` resolvem a chave pelo mapa de
  layout (`devteam_doc_path "$REPO_ROOT" reuse-guidelines`). O `.csv` não aparece mais no arquivo.
  O gate agora lê o mesmo registro `.md` que `/devteam:rule` escreve e `scripts/reuse-lint.sh:39` lê.

### 4. `flow-path-rewrites-move-docs-development-but-shipped-scripts-hardcode-it` → ✅ Feito

- **Janela:** `d958922` (2026-10-02, "fix(render): emit tool rewrites for opencode and codex, **drop
  the docs/development path rewrite**") tocou `scripts/lib/tool-map.json`.
- **Evidência no `HEAD`:** `scripts/lib/tool-map.json:9` e `:40` — "`"path_rewrites": {}`" nos três
  providers. Sem reescrita de prefixo, não há divergência contra os scripts; e os três scripts
  citados passaram a resolver o caminho pelo mapa de layout:
  `scripts/new-adr.sh:26` (`DOCS_ROOT_SH`), `scripts/reuse-lint.sh:40`,
  `scripts/hooks/stop/03e-adr-gap-check.sh:49`.
- **Efeito colateral observado (vira achado do Eixo C? não — Porta 3):** `apply_path_rewrites`
  (`scripts/lib/render_provider.py:87`) continua sendo chamada em 4 pontos (`:880,:909,:937,:973`)
  sobre mapas agora sempre vazios. É código morto por dados, não por estrutura, e o tema cai na
  Porta 3 contra o próprio fingerprint pai: mesmo alvo, mesma causa raiz.

### 5. `auto-install-sh-bash-source-fallback-resolves-to-cwd-and-sources-project-lib` → 🟡 Parcialmente feito

- **O que foi feito:** `scripts/install.sh:59-66` substituiu o fallback `${BASH_SOURCE[0]:-$0}` por
  uma guarda de arquivo real — "`if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then`"
  — com o comentário que explica por quê (`:55-62`). Esse sub-escopo está sanado.
- **O que falta, reconfirmado:** `scripts/install.sh:24` —
  "`_dta_py="$(dirname "${BASH_SOURCE[0]}")/lib/python.sh"`" — está **3 linhas depois** de
  `set -euo pipefail` (`:21`) e **sem** a expansão `:-`. Sob `curl … | bash`, `BASH_SOURCE[0]` é
  inexistente e a linha aborta o instalador com `BASH_SOURCE[0]: unbound variable` antes de qualquer
  guarda. É o mesmo padrão que o fingerprint descreve, no mesmo arquivo, reintroduzido por `d454f63`
  no mesmo dia da marca (já registrado como reversão silenciosa em 2026-11-14).
- **Reversão silenciosa:** sim, e já anotada. O arquivo passou de 947 para **1.405 linhas**.

### 6. `auto-ci-never-executes-install-sh-nor-new-adr-sh-only-shellcheck-gate` → 🟡 Parcialmente feito

- **O que foi feito:** `new-adr.sh` passou a rodar sob sua invocação documentada em testes, e os
  instaladores delegados rodam em fixture.
- **O que falta, reconfirmado verbatim:** `.github/scripts/ci/provider/40-install-fixture.sh:19-21` —
  "`if [ "$PROVIDER" = "claude" ]; then / echo "claude fixture install: skipped (Claude installer
  downloads from network; covered by contract.sh against staging)" / exit 0`". As 1.405 linhas de
  `scripts/install.sh` continuam sem nenhuma execução: as 15 referências a `install.sh` em
  `tests/` e `.github/` são leitura de texto ou helpers de fixture (`_install_sh_project`), nunca
  `bash scripts/install.sh`.

### 7. `auto-github-actions-pinned-to-mutable-major-tags` → 🟡 Parcialmente feito

- **Medição no `HEAD`:** 52 `uses:` em `.github/workflows/`; **32 fixados em SHA de 40 caracteres**;
  20 não fixados, dos quais 3 são workflows reutilizáveis locais (`./.github/workflows/…`, que não
  têm SHA a fixar) → **17 ações de terceiros em tag major mutável**, idêntico à medição de
  2026-11-21: `actions/checkout@v4` ×9, `actions/setup-python@v5` ×5, `actions/setup-node@v4` ×3.
- Dois deles carregam a dívida por escrito: "`actions/setup-node@v4 # not SHA-pinned: same as
  ci.yml; pin after verifying the SHA`".
- **Sem movimento em um pass.** A anotação 🟡 de 2026-11-21 é reconfirmada sem alteração de número.

### Reverificação da única marca 🔴 do banco

`docs-sync-reports-index-preamble-declares-archive-index-trigger-less-while-stop-99b-dispatches-it`
(🔴 reaberto em 2026-10-10) **segue 🔴, e agravado**. `docs/reports/_index.md:23-26` ainda afirma:
"**That script currently has no trigger** — no hook, no CI job, no installer call — **so rotation
has never run**". Nenhuma das duas metades é verdadeira no `HEAD`:
`scripts/hooks/stop/99b-archive-index.sh` existe e dispara o helper, **e a rotação rodou** — o
commit `e2acb36` (2026-11-24) moveu a seção de 2026-08-21 para o arquivo morto, e a rotação da
seção de 2026-08-28 estava no disco durante este pass. O bloco está dentro das linhas 1-120 que a
Fase 0 deste prompt lê antes de qualquer outra coisa.

---

## Fase 1b — Validade dos 93 achados abertos

**Cobertura: 93 de 93 (100%). Mortalidade: 0% — 0 🟢, 0 ⚰️.**

**Método, em duas camadas.** (a) **Existência do alvo:** os 76 caminhos distintos declarados em
`alvo:` foram testados com `git cat-file -e HEAD:<path>` — **76 de 76 existem**, logo nenhum
⚰️ Obsoleto por desaparecimento. (b) **Interseção com o delta:** para cada linha do conjunto aberto
foram extraídos *todos* os caminhos citados (não só o `alvo:`, por causa da nota de método de
2026-10-17) e cruzados com os 130 arquivos do delta. **22 achados abertos tiveram pelo menos um
arquivo citado tocado** desde `17bfb26` — são os únicos que poderiam ter sido corrigidos de
passagem, e os 22 foram reverificados um a um no `HEAD`. Os 71 restantes não tiveram nenhum arquivo
citado tocado em 65 commits: nada pôde resolvê-los nem torná-los obsoletos.

**Os 22 reverificados — todos seguem reproduzindo:**

| Fingerprint | Evidência no `HEAD` |
|---|---|
| `agent-mobile-developer-routing-rules-restates-five-runner-matrix` | `agents/mobile-developer.md:152` — a matriz de 5 runners (`jest`, `vitest`, `flutter test`, `xcodebuild test`, `./gradlew test`) segue inline (re-ancorado de `:149`) |
| `agent-orchestrator-missing-from-plan-mode-loaders-gate` | `helpers/agent-lint.sh:374` — `PLAN_MODE_LOADERS` com 7 nomes; `git grep -l plan-mode/SKILL.md HEAD -- agents/` devolve **8**, `orchestrator.md` fora do gate |
| `agent-product-analyst-briefing-load-nested-under-backlog-output-gate` | `agents/product-analyst.md` em **exatamente 211 linhas** (= `AGENT_LIMIT`); `grep -ic briefing` = **1** ocorrência |
| `agent-product-analyst-step6-gates-isolated-infra-on-docker-and-inlines-compose-probe` | `agents/product-analyst.md:168` — a sonda `ls docker-compose.yml …` segue inline (re-ancorado de `:151-155`) |
| `agent-review-agent-roster-hardcoded-in-five-places-no-canonical-home` | `scripts/lib/devteam/review_triggers.py:17` — `REVIEW_AGENTS = ("qa-specialist", "code-reviewer", "backend-reviewer", "frontend-reviewer")` |
| `auto-canonical-facts-scans-vendored-third-party-trees-with-no-legal-fix` | `helpers/canonical-facts.json:5` — `"skills"` em `paths`, sem exclusão; **281 `.md` sob `skills/third-party/`** (285 → 281) |
| `auto-ipc-trusted-sender-rule-has-no-gate-only-a-wiki-note-to-grep` | `git grep -c ipcMain.handle HEAD -- .github/scripts/ci/05-app.sh` → **0**; `app/src/main/security.ts:249` segue exportando `trustedHandler` sem gate |
| `auto-no-gate-validates-claude-md-file-structure-tree-against-real-tree-…` | nenhum gate de "file structure" em `helpers/`; `scripts/hooks/lib/` tem **14** arquivos |
| `auto-orphan-skill-scan-user-invocable-parser-overruns-into-next-table` | `helpers/orphan-skill-scan.sh:37` — o `awk` segue terminando em `/^### /`, que não casa `#### User-Invocable Commands` |
| `auto-archive-index-appends-archive-before-index-rewrite-no-rollback` | `helpers/archive-index.sh:145` (`cat … >> "$archive_file"`) 17 linhas antes do `mv` de `:162`, sem rollback; último commit no arquivo é `d131961` (2026-10-02) |
| `auto-stamp-code-signed-cjs-outside-every-js-gate-in-the-tree` | `.github/scripts/release/stamp-code-signed.cjs` existe no `HEAD` e segue fora de `eslint` (cwd `app/`), de `SHELLCHECK_TARGETS` e de `03-python.sh` |
| `docs-sync-commands-md-security-row-omits-full-audit-mode-spawns` | `CLAUDE-md/commands.md:38` — "`| \`/devteam:security\` | security-specialist + software-architect |`" |
| `docs-sync-preferences-retire-checklist-restates-mirror-list-omits-docs-pair-and-invents-readme-row` | `CLAUDE-md/preferences.md:48` segue listando "the install.sh heredoc, this file, `skills/shared/user-preferences/SKILL.md`, `README.md` worktree table" (re-ancorado de `:42`) |
| `docs-sync-preferences-sync-lint-two-of-five-mirrors-key-presence-only` | `helpers/preferences-sync-lint.sh:28-31` — `MIRRORS` com **2** entradas |
| `docs-sync-telemetry-fresh-install-default-documented-true-while-install-sh-writes-false-…` | `scripts/lib/preferences-defaults.json:13` — `"telemetry": true`; `scripts/install.sh:1224` segue imprimindo `"telemetry": false` no caminho não-interativo |
| `flow-orchestrator-route-table-covers-10-of-42-commands-no-gate` | `agents/orchestrator.md:46-50` — 5 linhas nomeando **10** comandos; `commands/` tem **47** arquivos (42 → 47) |
| `flow-pr-md-pr-creation-github-only-while-review-md-is-platform-neutral` | `commands/pr.md` — 5 ocorrências de `gh pr` / GitHub no caminho central, sem alternativa |
| `flow-claude-md-no-agent-command-list-says-seven-omits-push-and-merge` | `CLAUDE-md/commands.md:69` — "**All seven** name `technical-writer`" enumerando 7, contra os **9** de `scripts/lib/commands.json:7` (`_filler_agent_note`: inclui `push` e `merge`) |
| `gov-interaction-mode-key-ungated-and-undocumented-outside-commands-json` | `git grep interaction_mode HEAD -- helpers/ .github/` → vazio; 0 ocorrências em `CLAUDE.md` / `CLAUDE-md/` |
| `ref-readme-sync-gate-discovers-only-pt-br-suffix-blind-to-inverted-en-suffix-pair` | `.github/scripts/ci/02-readme-sync.sh` inalterado; o par `metrics-last-20-days.md` + `.en.md` segue fora da descoberta |
| `skill-git-workflow-type-prefixes-vs-worktree-context-title-branch-naming` | `skills/shared/git-workflow/SKILL.md:29-30` — `fix/*`, `hotfix/*` contra o `<context>/<brief-title>` do `worktree` |
| `token-seo-detection-signals-costs-25kb-skill-load-at-three-spawn-gates` | `skills/design/seo-optimization/SKILL.md` em **25.107 B** exatos, inalterado; os 3 gates de spawn seguem carregando a skill inteira |

### Re-medições — 4 fingerprints abertos mediram diferente

| Fingerprint | Registrado | `HEAD` | Direção |
|---|---|---|---|
| `token-wiki-retrieval-index-13-7kb-read-whole-by-18-agents-with-no-cap` | 13.715 B → 27.768 B (2026-11-14) | **29.148 B** | **pior** — 2,1× o registro original, 5% em uma semana |
| `flow-orchestrator-route-table-covers-10-of-42-commands-no-gate` | 10 de 42 | **10 de 47** | **pior** — o delta somou 5 comandos (`brief`, `brand`, `briefing`, `design-system`, `layout`) e nenhum entrou na tabela |
| `auto-canonical-facts-scans-vendored-third-party-trees-with-no-legal-fix` | 285 arquivos | **281 arquivos** | melhor em 4, sem mudança estrutural |
| `skill-orchestration-spawn-integrity-unreachable-from-devteam-commands` | "zero dos 34 comandos carrega a skill; única ocorrência é prosa em `architect.md:22`" | **8 de 47** comandos a citam (`architect`, `brand`, `brief`, `design-system`, `layout`, `release-qa`, `spec`, `sprint`) | **melhor** — mas por citação em prosa, não por carga: o achado segue aberto, e é o pai do achado novo do Eixo E |

### Por que 0% de mortalidade não é imobilidade

O delta foi de 65 commits e 130 arquivos — o 4º maior dos últimos seis passes. **22 dos 93 alvos
abertos (24%) foram tocados por ele e os 22 seguem reproduzindo.** Dois mediram pior e um deles
(`token-wiki-retrieval-index-…`) cresceu 5% em sete dias sem teto. O zero diz que o delta foi
autoral — novos comandos, nova skill de design, empacotamento Windows, releases do app — e não
corretivo sobre o banco.
