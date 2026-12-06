# Fase 1 e 1b — Modo Guardião — 2026-12-05

**Baseline:** `HEAD` = `94e3261` · **Baseline anterior:** `efcce59` · delta de **613 commits e
1.349 arquivos** — o maior delta por contagem de arquivos em toda a história do banco (o recorde
anterior era 728 arquivos em 2026-10-02, e 880 em 2026-11-07).

**Árvore rastreada limpa** durante todo o pass: `git status --porcelain | grep -v '^??'` sai vazio.
Há 14 entradas não rastreadas (o lote `autopilot` em `.dev-team-agents/`, `model_pricing.py`,
`legacy-routing-v4.md` e `.devteam-rm-probe`), nenhuma delas alvo de achado. Logo **toda a
evidência deste pass foi lida do disco**, não de `git show HEAD:<path>` — o protocolo dos passes de
2026-10-24, 2026-11-07 e 2026-11-28 não se aplica aqui.

## Conjuntos da Fase 0

105 fingerprints vivos em `docs/reports/_index.md` (`grep -cE '^- \`[a-z]'` → 105).

| Conjunto | N | Composição |
|---|---|---|
| **Verificável** (✅ + ⚠️) | **7** | 4 ✅ limpos · 3 ✅ já anotados 🟡 · 0 ⚠️ |
| **Exclusão** (🟢 + ⚰️ + ↩️) | **4** | 3 🟢 · 1 ⚰️ |
| **Aberto** (sem marcador) | **94** | 8 HIGH · 31 MEDIUM-HIGH · 35 MEDIUM · 17 LOW-MEDIUM · 3 LOW |

> **Nota de método — falso positivo de marcador.** Uma varredura ingênua por `✅` na linha dá **8**
> no conjunto verificável, não 7. A oitava é
> `docs-sync-reports-index-preamble-declares-archive-index-trigger-less-while-stop-99b-dispatches-it`
> (`_index.md:133`), cuja **descrição** contém a frase "o fingerprint citado no próprio aviso está
> ✅ Executed em `:144`". O marcador de status vive **depois** do último link `[report](…)`; a
> classificação deste pass lê só essa cauda. A entrada é 🔴 reaberta, portanto pertence ao conjunto
> aberto. Passes futuros devem classificar pela cauda, nunca pela linha inteira.

O conjunto verificável segue em **7** — o mesmo de 2026-11-28, e pelo mesmo motivo registrado lá: a
rotação de `e2acb36` levou as marcas ✅ para `_index-archive-2026-Q3.md`, que a Fase 0 não lê. Sete
entradas dispensam amostragem: **7 de 7 (100%)** verificadas.

---

## FASE 1 — Verificação ancorada no git

Janela de marcação: todas as 7 entradas carregam `✅ **Executed:** 2026-10-02`. A janela
`--since=2026-10-02 --until=2026-10-04` contém **196 commits**.

A **nota de método de 2026-10-17** foi aplicada às 7: o campo `alvo:` nomeia o arquivo que
*descreve* o problema, não o arquivo corrigido. A janela foi consultada contra o caminho realmente
remediado em cada caso.

### Placar

| Marca verificada | N |
|---|---|
| ✅ **Feito** | **5** |
| 🟡 **Parcialmente feito** | **2** |
| 🔴 **Não feito** | **0** |

**71,4% confirmado · 0% reaberto novo** — terceiro pass consecutivo em zero 🔴 nova (2026-11-28,
2026-12-05; 2026-11-21 havia quebrado a série em 4,5%). Os 71,4% são aritmética da rotação, não
qualidade: das 7 que sobraram no alcance do Guardião, 3 já chegaram anotadas 🟡 de passes
anteriores, e 1 dessas 3 **fechou** neste pass.

---

### ✅ 1. `ref-comments-policy-routing-table-points-to-sections-dir-not-references`

- **Marca original:** ✅ Executed 2026-10-02 · **Verificada:** ✅ **Feito**
- **Commit da janela:** `c19f060` (2026-10-02, "fix(agents): delegate worktree isolation to the
  shipped skill, load spec-gate in developer agents") — tocou o alvo.
- **Diff que importa:**
  ```
  -| Python files in scope | `skills/shared/comments-policy/sections/type-annotations.md` |
  +| Python files in scope | `skills/shared/comments-policy/references/type-annotations.md` |
  ```
  (as três linhas da tabela, idem para `aaa-pattern.md` e `anti-patterns.md`)
- **Evidência no HEAD:** `skills/shared/comments-policy/SKILL.md:108-110` — "`| Python files in
  scope | \`skills/shared/comments-policy/references/type-annotations.md\` |`"; os três arquivos
  existem em `references/` (`ls` → `aaa-pattern.md`, `anti-patterns.md`, `type-annotations.md`).
- **Reversão silenciosa:** nenhuma — `git log --oneline --since=2026-10-02 -- <path>` não mostra
  retorno a `sections/`.
- **Nota:** `sections/` continua existindo com outro conteúdo (`generic.md`, `go.md`,
  `javascript-typescript.md`, `python.md`), exatamente como o achado descrevia. A tabela não aponta
  mais para lá.

### ✅ 2. `docs-sync-preferences-mirror-registry-names-readmes-omits-docs-pair`

- **Marca original:** ✅ Executed 2026-10-02 · **Verificada:** ✅ **Feito**
- **Commit da janela:** `c19f060` (2026-10-02) — localizado por
  `git log -S'docs/user-preferences.pt-BR.md' -- CLAUDE.md`.
- **Evidência no HEAD:** `CLAUDE.md:315` — "`| \`docs/user-preferences.md\` /
  \`docs/user-preferences.pt-BR.md\` — schema block, key table and effects table | Documentation |`".
  As linhas `README.md` / `README.pt-BR.md` saíram do registro de espelhos; os dois arquivos
  `docs/user-preferences{,.pt-BR}.md` existem, e `auto_learn_before_commit` está presente nos dois
  (`grep -rln` → ambos) junto de `scripts/lib/preferences-defaults.json`.
- **Reversão silenciosa:** nenhuma.

### ✅ 3. `auto-stop-03c-reuse-lint-gates-on-csv-registry-while-harness-writes-md`

- **Marca original:** ✅ Executed 2026-10-02 · **Verificada:** ✅ **Feito**
- **Commit da janela:** `ddeaee6` (2026-10-02, "fix(hooks): let exit 2 win over SIGPIPE, scope the
  full-suite guard, retire stale worktree sessions") — tocou o alvo.
- **Diff que importa:**
  ```
  -REGISTRY="$REPO_ROOT/docs/development/reuse-guidelines.csv"
  +REGISTRY="$REPO_ROOT/docs/development/reuse-guidelines.md"
  ```
- **Evidência no HEAD:** `scripts/hooks/stop/03c-reuse-lint.sh:22` — "`REGISTRY_REL="docs/development/reuse-guidelines.md"`",
  e o caminho passou a ser resolvido pelo mapa de layout em `:26`
  (`REGISTRY_REL="$(devteam_doc_path "$REPO_ROOT" reuse-guidelines)"`), o que é **mais** do que o
  achado pedia. Nenhuma ocorrência de `.csv` sobrou em `scripts/hooks/`, `scripts/lib/` ou
  `helpers/`.
- **Reversão silenciosa:** nenhuma.

### ✅ 4. `flow-path-rewrites-move-docs-development-but-shipped-scripts-hardcode-it`

- **Marca original:** ✅ Executed 2026-10-02 · **Verificada:** ✅ **Feito**
- **Commit da janela:** `d958922` (2026-10-02, "fix(render): emit tool rewrites for opencode and
  codex, **drop the docs/development path rewrite**") — tocou o alvo; `88834b6` da mesma janela
  tocou os scripts.
- **Evidência no HEAD:** `scripts/lib/tool-map.json:9`, `:40` e o bloco do codex — `path_rewrites`
  é `{}` nos três providers, portanto a reescrita que divergia dos scripts deixou de existir. Os
  três consumidores passaram a resolver o caminho pelo mapa de layout em vez de codificá-lo:
  `scripts/new-adr.sh:25-29` (`DOCS_ROOT="docs"` + `devteam_docs_root "$PWD"`),
  `scripts/hooks/stop/03e-adr-gap-check.sh:49-54` (`docs-root.sh` + `ADR_PATTERN`).
- **Reversão silenciosa:** nenhuma.
- **Nota:** a remediação escolhida foi o inverso da proposta (remover a reescrita em vez de
  propagá-la), e fecha o achado do mesmo jeito — razão pela qual a reconstrução pelo git é
  obrigatória: inferir a remediação do enunciado do problema teria dado 🔴 aqui.

### ✅ 5. `auto-install-sh-bash-source-fallback-resolves-to-cwd-and-sources-project-lib`

- **Marca original:** ✅ Executed 2026-10-02, anotada 🟡 em 2026-11-07 e reconfirmada 🟡 em
  2026-11-28 · **Verificada:** ✅ **Feito — o sub-escopo pendente fechou**
- **Escopo original (janela):** `d454f63` e `88834b6` (2026-10-02, "stop install.sh sourcing from
  the piped CWD") tocaram `scripts/install.sh`. Confirmado.
- **Sub-escopo que mantinha o 🟡:** `scripts/install.sh:24`,
  `_dta_py="$(dirname "${BASH_SOURCE[0]}")/lib/python.sh"`, sem `:-`, três linhas depois de
  `set -euo pipefail` — abortava sob `curl … | bash` com `BASH_SOURCE[0]: unbound variable`.
- **Evidência no HEAD:** `grep -n '_dta_py' scripts/install.sh` → **nenhuma ocorrência**. A
  variável foi removida. Toda referência a `BASH_SOURCE` restante é guardada ou é comentário:
  `:68` — "`if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then`", `:69` dentro do
  guard, e `:52-54` documenta explicitamente a armadilha — "`Piped into bash (\`curl … | bash\`)
  BASH_SOURCE is empty: a bare \`${BASH_SOURCE[0]}\` is an unbound-variable error under \`set -u\`,
  which aborted`". `grep -nE '\$\{BASH_SOURCE\[0\]\}'` não acha uso desguardado.
- **Quem fechou:** `0c20259` (2026-11-28, "fix(scripts): refuse the v2 installer in a bound
  project") — **dentro deste delta** (`git merge-base --is-ancestor efcce59 0c20259` → verdadeiro),
  e portanto depois do pass de 2026-11-28, que reconfirmou o 🟡 contra `efcce59` corretamente.
- **Medição:** `scripts/install.sh` passou de **1.405 para 1.498 linhas** (947 no registro
  original). O arquivo segue crescendo; o bug nomeado não.

### 🟡 6. `auto-ci-never-executes-install-sh-nor-new-adr-sh-only-shellcheck-gate`

- **Marca original:** ✅ Executed 2026-10-02, anotada 🟡 em 2026-11-21 e 2026-11-28 ·
  **Verificada:** 🟡 **Parcialmente feito**
- **O que avançou neste delta:** `scripts/install.sh` **passou a ser executado de verdade**, o que
  era o sub-escopo central do 🟡. `tests/test_bound_project_update_guard.py:145-146` roda
  `subprocess.run(["bash", str(INSTALL_SH)], cwd=str(cwd), env=self.env, …)`, e `:283-296`
  (`_downloaded_copy`) monta deliberadamente o cenário `curl … | bash` — "`install.sh\` as update.sh
  runs it: a lone file, with a \`lib/\` someone put beside it`" — plantando `lib/python.sh` e
  `lib/state.sh` num diretório gravável por todos e afirmando em `:310` que nada foi sourced
  ("`install.sh sourced a library from a world-writable lib/`"). O arquivo entrou por `309d3e7`
  (2026-11-28, "test(hooks): cover the bound-project update guard"), **dentro deste delta**, e roda
  sob `.github/scripts/ci/03-python.sh:25` (`python3 -m unittest discover -s tests -t tests`).
  Isto é execução sob invocação documentada, não leitura de texto.
- **O que falta, exatamente:** a invocação documentada do **provider Claude** segue nunca
  executada. `.github/scripts/ci/provider/40-install-fixture.sh:18-21` —
  "`if [ "$PROVIDER" = "claude" ]; then / echo "claude fixture install: skipped (Claude installer
  downloads from network; covered by contract.sh against staging)" / exit 0`". O arquivo não foi
  tocado por commit algum da janela de 2026-10-02 nem por este delta (último toque `0d896b7`,
  2026-09-30). As demais referências a `install.sh` em `.github/` seguem sendo leitura de texto:
  `slim-bootstrap.sh:129` (`sed -n 's/^KEEP_ROOT=…'`), `:166` (`grep -qF`), `04-packaging.sh:40`.
- **Por que não é ✅:** a execução nova veio por `309d3e7` (2026-11-28), **fora da janela de
  marcação**, e cobre o caminho do update guard, não a fixture do provider que o achado nomeia.
- **Por que não é 🟢:** o gate nomeado (`40-install-fixture.sh:19-21`) está intacto e verbatim.

### 🟡 7. `auto-github-actions-pinned-to-mutable-major-tags`

- **Marca original:** ✅ Executed 2026-10-02, anotada 🟡 em 2026-11-21 e 2026-11-28 ·
  **Verificada:** 🟡 **Parcialmente feito — e a condição que a recomendação impunha expirou**
- **Medição no HEAD** (`grep -rhoE 'uses:\s*\S+' .github/workflows/*.yml | sort | uniq -c`), 52
  `uses:` no total:

  | Forma | N |
  |---|---|
  | SHA de 40 caracteres | **34** |
  | Workflow reutilizável local (`./.github/workflows/…`) | 3 |
  | **Tag major mutável** | **15** |

  As 15: `actions/checkout@v7` ×9, `actions/setup-python@v7` ×5, `actions/setup-node@v7` ×1.
- **O que a metade recomendada entregou:** `ruby/setup-ruby` está **SHA-pinned nos três usos**
  (`release.yml:202`, `release.yml:903`, `winget-manifests.yml:42` — todos
  `ruby/setup-ruby@14594264cd68ce8a2345dd349bc3d138a4ef85c8 # v1.327.0`). Era o único terceiro
  nomeado pela recomendação. Feito.
- **A condição expirou, e isso é novo:** a recomendação dizia para "deixar `actions/*` na tag major
  **até existir config Dependabot para `github-actions`**". Essa config existe —
  `.github/dependabot.yml`, 118 B, `package-ecosystem: "github-actions"`, `interval: "weekly"` —
  e entrou por `2cdec4d` (2026-10-02), **a mesma janela de marcação**. A dispensa que sustentava o
  "deixar como está" caiu no dia em que a marca foi posta; as 15 ações seguem em tag mutável há
  **63 dias** sob uma condição já satisfeita.
- **Agravante:** os comentários de dívida que 2026-11-21 registrou por escrito
  (`# not SHA-pinned: … pin after verifying the SHA`) **não existem mais** —
  `grep -rn 'not SHA-pinned' .github/workflows/*.yml` sai vazio. A dívida saiu do texto sem sair do
  código.
- **Mudança de versão sem mudança de forma:** as majors foram bumpadas (`checkout@v4`→`v7`,
  `setup-python@v5`→`v7`, `setup-node@v4`→`v7`) e o total caiu de 17 para 15, mas a propriedade do
  achado — quem controla a tag controla o CI — é idêntica.

---

## FASE 1b — Validade dos 94 achados abertos

**Cobertura: 94 de 94 (100%)** para existência de alvo; **47 de 94 (50%)** para reprodução medida,
sendo exatamente o subconjunto cujo alvo foi tocado pelo delta de 1.349 arquivos — o critério de
priorização da Fase 0. Os 47 não tocados permanecem como estavam; nenhum deles foi reaberto ou
reclassificado sem evidência.

### Mortalidade do pass: **1,06%** (1 de 94)

| Marca | N | Qual |
|---|---|---|
| 🟢 Resolved | **0** | — |
| ⚰️ Obsoleto | **1** | `token-graphify-setup-os-detection-30-lines-diverges-from-tool-installers` |

**`token-graphify-setup-os-detection-30-lines-diverges-from-tool-installers` → ⚰️ Obsoleto.**
`skills/devops/graphify-setup/SKILL.md` não existe no HEAD. `bd959c6` (2026-11-29,
"refactor!: remove the graphify plugin") removeu a skill e o plugin; a decisão está em
`docs/development/adrs/0075-plugins-declare-mcp-servers-and-codegraph-replaces-graphify.md`. O
único resquício do caminho está em `.claude/worktrees/charming-wilbur-2ab030/`, uma worktree
local não rastreada. Alvo morto por remoção deliberada, não por correção — daí ⚰️ e não 🟢.

### O zero de 🟢 não é imobilidade

**47 dos 94 alvos abertos (50%) foram tocados por este delta** — a maior proporção já registrada em
termos absolutos, empatada em percentual com 2026-10-10 — **e os 47 seguem reproduzindo**. Nenhum
foi corrigido de passagem. Num delta de 613 commits, isso é o indicador relevante: o volume de
mudança não encostou em nenhuma das 94 dívidas registradas.

### 11 fingerprints abertos mediram **pior** — e dois são saltos de ordem de grandeza

| Fingerprint | No registro | No HEAD `94e3261` | Fator |
|---|---|---|---|
| `token-wiki-retrieval-index-13-7kb-read-whole-by-18-agents-with-no-cap` | 13.715 B | **48.335 B** | **3,52×** |
| `gov-committed-install-copy-stale-vs-source-no-gate` | 58 de 664 arquivos divergem, 16 sem contrapartida | **290 entradas divergem** (scripts 258, skills 21, commands 9, agents 2); `scripts/` 438 na fonte × **288** na cópia = **150 sem contrapartida** | **5,0× / 9,4×** |
| `docs-sync-install-opencode-claims-22-command-keys-while-renderer-emits-42` | 22 documentadas × 42 emitidas | 22 documentadas × **54** emitidas (`ls commands/*.md`) | lacuna 20 → **32** |
| `token-151-skills-flat-symlinked-into-claude-skills-index-12751-chars-per-context` | 151 skills | **183** skills (`find skills -name SKILL.md`); 185 entradas em `.claude/skills/` | 1,21× |
| `agent-project-context-delegation-claims-recent-git-log-absent-from-skill-18x` | 18 de 18 agentes afirmam; `grep -ic 'git log'` na skill = 1 | **19 de 19** agentes afirmam; `grep -ic 'git log'` = **0** | lacuna total |
| `token-run-banner-sentence-verbatim-in-30-commands-11-5kb` | 30 de 47 comandos | **35 de 54** comandos | 1,17× |
| `token-plan-mode-execution-strategy-gate-duplicates-orchestration-loaded-by-26` | 7 agentes + 19 comandos; skill ~206 linhas | **8 agentes + 36 comandos**; skill **270 linhas** | consumidores 26 → **44** |
| `flow-orchestrator-route-table-covers-10-of-42-commands-no-gate` | 10 de 42 (depois 10 de 47) | **8 de 54** (`grep -c 'devteam:' agents/orchestrator.md`) | cobertura 24% → **15%** |
| `auto-canonical-facts-scans-vendored-third-party-trees-with-no-legal-fix` | 285 arquivos sob `skills/third-party/` | **287** | 1,01× |
| `token-project-context-untrusted-table-duplicated-headerless-19-agents` | 371 linhas, separador órfão em `:311-318` | **374** linhas, separador órfão em `:314` (`-----------\|------------\|`), § em `:294` | persiste |
| `gov-interaction-mode-key-ungated-and-undocumented-outside-commands-json` | ungated | **55** ocorrências em `scripts/lib/commands.json`; fora dele, só ADRs e relatórios — nenhum gate, nenhuma doc de usuário | persiste |

### Re-ancoragens (número de linha obsoleto, alvo vivo)

| Fingerprint | Antes | No HEAD |
|---|---|---|
| `docs-sync-telemetry-fresh-install-default-documented-true-while-install-sh-writes-false-without-consent` | `CLAUDE.md:370` · `install.sh:1181` | `CLAUDE.md:318` ("all default to `true` in a fresh file") · `scripts/install.sh:1300` (`TELEMETRY_VALUE="false"`), `:1327` no caminho não-interativo · `skills/shared/user-preferences/SKILL.md:64,99` seguem `true` |
| `docs-sync-user-data-keep-root-omits-plugins-and-names-wrong-repo-only-skill` | `user-data.md:105` · `install.sh:400` | `CLAUDE-md/user-data.md:112` ("`KEEP_ROOT` … is `agents scripts skills templates commands`") × `scripts/install.sh:463` (`KEEP_ROOT=(agents scripts skills templates commands plugins)`) — `plugins` segue ausente da doc; `release-prep` segue em `:106` |
| `token-run-banner-sentence-verbatim-in-30-commands-11-5kb` | blockquote em `orchestration/SKILL.md:303-304`, § em `:185` | blockquote em `:321-324`, § *Spawn Integrity* em `:174` |
| `token-project-context-untrusted-table-duplicated-headerless-19-agents` | § em `:299-309`, duplicata `:311-318` | § *Untrusted Content* em `:294`, separador órfão em `:314` |
| `auto-canonical-facts-scans-vendored-third-party-trees-with-no-legal-fix` | `canonical-facts.json:3-8` | `helpers/canonical-facts.json:3-8` confirmado — `paths` = `agents`, `skills`, `commands`, `templates`, sem exclusão |

### Uma reprodução que mudou de direção, não de existência

`token-wiki-retrieval-index-13-7kb-read-whole-by-18-agents-with-no-cap` registrava "18 agentes que
carregam `project-context`". No HEAD, `grep -l 'project-context' agents/*.md` → **19 de 19**, logo o
multiplicador subiu. Mas `grep -c 'wiki' agents/*.md` encontra o termo em apenas **3** agentes: a
leitura do índice chega pela skill (`project-context/SKILL.md`), não por menção direta no corpo do
agente. O achado reproduz pelo caminho que descreve (`:151` manda ler o índice inteiro, hoje 48 KB,
em 19 spawns), não pela contagem de menções literais. Registrado para que o próximo pass não trate
os 3 como refutação.

### Alvo verificado como vivo, sem medição nova

Os 47 fingerprints cujo alvo o delta não tocou tiveram existência de arquivo confirmada e nada
mais. Não é cobertura de reprodução, e este relatório não a declara como tal.
