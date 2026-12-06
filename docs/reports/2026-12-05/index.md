# Auditoria Guardiã — 2026-12-05

**Data:** 2026-12-05 · **Baseline:** `HEAD` = `94e3261` · **Baseline anterior:** `efcce59`

> **O achado principal deste pass é que a Fase 0 lê o preâmbulo do banco por offset fixo
> (`sed -n '1,120p'`) e o preâmbulo acabou de alcançar a linha 120.** A legenda de status termina
> exatamente em `:120` no `HEAD`; a linha da tabela Estatísticas que **este pass é obrigado a
> escrever** a empurra para 121. As primeiras linhas a sair da janela são, de baixo para cima,
> `✅ Executed`, `⚠️ Partial`, `↩️ Reverted`, `🟢 Resolved` e `(no marker)` — as definições que
> constituem o conjunto de exclusão e o conjunto verificável da própria Fase 0. A posição do `-->`
> subiu 109 → 110 → 111 → 112 → 114 → 116 → 117 → 119 → **120** em 12 passes, ~1 linha por pass, e
> `sed` não avisa quando a janela termina no meio de um bloco. Não há gate. **Confirmado dentro
> deste pass:** depois de escrever a row de Estatísticas de hoje, o `-->` está em **121** e a Fase 0
> já entrega um comentário sem fechamento. A legenda ainda cabe com 3-4 linhas de folga; no ritmo
> medido de ~1 linha/pass, a perda das definições começa em ~3 passes e se completa em ~8.

---

## Método

Pass de auditoria guardiã em três metades: verificar o que passes anteriores afirmam ter
implementado, revalidar os achados ainda abertos, descobrir achados novos. Toda evidência é
`path:linha` + trecho citado, relocalizada no `HEAD` atual; números de linha de relatórios antigos
tratados como obsoletos por padrão.

**Delta de 613 commits e 1.349 arquivos** desde `efcce59` — o maior por contagem de arquivos em toda
a história do banco (recordes anteriores: 880 em 2026-11-07, 728 em 2026-10-02). Concentrado em
`.dev-team-agents/skills` (329), `app/src` (256), `app/test` (126), `.dev-team-agents/scripts` (96),
`scripts/lib` (66), `tests` (65), `docs/wiki` (57), `docs/development` (54).

**Árvore rastreada limpa** durante todo o pass — primeira vez desde 2026-11-14. As 14 entradas não
rastreadas são o espelho instalado de `.dev-team-agents/` e `.devteam-rm-probe`, nenhuma alvo de
achado. Logo toda a evidência veio **do disco**; o protocolo de `git show HEAD:<path>` dos passes de
2026-10-24, 2026-11-07 e 2026-11-28 não se aplica.

**Nota de método de 2026-10-17** (o campo `alvo:` nomeia o arquivo que descreve o problema, não o
corrigido) aplicada às 7 entradas da Fase 1.

**Nota de método nova — falso positivo de marcador.** Classificar o conjunto verificável por `grep '✅'`
na linha inteira dá 8 entradas; o correto é 7. A oitava
(`docs-sync-reports-index-preamble-declares-archive-index-trigger-less-while-stop-99b-dispatches-it`)
contém "está ✅ Executed em `:144`" na **descrição**, e seu marcador real é 🔴. O marcador de status
vive sempre depois do último link `[report](…)`; passes futuros devem ler só essa cauda.

---

## Fase 1 — Modo Guardião

**Cobertura: 7 de 7 (100%).** O conjunto verificável segue em 7 — o mesmo de 2026-11-28, e pela
mesma causa registrada lá: a rotação de `e2acb36` levou as marcas ✅ para
`_index-archive-2026-Q3.md`, que a Fase 0 não lê. Sete entradas dispensam amostragem.

| Marca verificada | N |
|---|---|
| ✅ **Feito** | **5** |
| 🟡 **Parcialmente feito** | **2** |
| 🔴 **Não feito** | **0** |

**71,4% confirmado · 0% reaberto novo** — terceiro pass em zero 🔴 nova (2026-11-28 e este;
2026-11-21 havia quebrado a série em 4,5%). Os 71,4% são aritmética da rotação, não qualidade: das 7
no alcance do Guardião, 3 chegaram anotadas 🟡 de passes anteriores, e **uma dessas 3 fechou**.

**O que fechou:** `auto-install-sh-bash-source-fallback-resolves-to-cwd-and-sources-project-lib`.
O sub-escopo que sustentava o 🟡 desde 2026-11-07 — `scripts/install.sh:24`,
`_dta_py="$(dirname "${BASH_SOURCE[0]}")/lib/python.sh"` sem `:-` sob `set -euo pipefail` — não
existe mais: `grep -n '_dta_py'` sai vazio, e `:52-54` documenta a armadilha por escrito. Fechado
por `0c20259` (2026-11-28), dentro deste delta.

**As 2 que seguem 🟡:**

- `auto-ci-never-executes-install-sh-nor-new-adr-sh-only-shellcheck-gate` — **avançou muito**:
  `scripts/install.sh` passou a ser executado de verdade em CI, via
  `tests/test_bound_project_update_guard.py:145-146` (`subprocess.run(["bash", str(INSTALL_SH)], …)`),
  que monta deliberadamente o cenário `curl … | bash` com um `lib/` gravável por todos, sob
  `.github/scripts/ci/03-python.sh:25`. Falta exatamente uma coisa: a invocação documentada do
  provider **Claude** segue pulada verbatim em `.github/scripts/ci/provider/40-install-fixture.sh:18-21`,
  arquivo sem toque desde `0d896b7` (2026-09-30).
- `auto-github-actions-pinned-to-mutable-major-tags` — **a condição da própria recomendação
  expirou**. A recomendação era fixar `ruby/setup-ruby` em SHA (feito nos 3 usos) e deixar
  `actions/*` em tag major "até existir config Dependabot para `github-actions`". Essa config existe
  desde `2cdec4d` (2026-10-02, **a mesma janela de marcação**): `.github/dependabot.yml`,
  `package-ecosystem: "github-actions"`. As **15** ações em tag mutável (`checkout@v7` ×9,
  `setup-python@v7` ×5, `setup-node@v7` ×1, de 52 `uses:` com 34 em SHA) estão assim há 63 dias sob
  uma dispensa já vencida — e os comentários de dívida que 2026-11-21 registrou
  (`# not SHA-pinned: … pin after verifying the SHA`) **não existem mais**: a dívida saiu do texto
  sem sair do código.

---

## Fase 1b — Validade dos achados abertos

**Cobertura: 94 de 94 (100%)** para existência de alvo; **47 de 94 (50%)** para reprodução medida —
exatamente o subconjunto cujo alvo o delta tocou.

### Mortalidade: **1,06%** (1 de 94) — 0 🟢 · 1 ⚰️

`token-graphify-setup-os-detection-30-lines-diverges-from-tool-installers` → ⚰️ Obsoleto:
`bd959c6` (2026-11-29) removeu o plugin graphify e a skill (ADR-0075). Alvo morto por remoção
deliberada, não por correção.

### O zero de 🟢 não é imobilidade

**47 dos 94 alvos abertos (50%) foram tocados por este delta — e os 47 seguem reproduzindo.**
Nenhum corrigido de passagem. Num delta de 613 commits, essa é a leitura que importa: o volume de
mudança não encostou em nenhuma das 94 dívidas registradas.

### 11 fingerprints abertos mediram pior — dois em ordem de grandeza

| Fingerprint (abreviado) | Registro | `HEAD` | Fator |
|---|---|---|---|
| wiki retrieval index | 13.715 B | **48.335 B** | **3,52×** |
| cópia instalada × fonte | 58 de 664 divergem, 16 sem par | **290 divergem**; `scripts/` 438 × **288** = **150 sem par** | **5,0× / 9,4×** |
| install-opencode "22 command keys" | 22 × 42 | 22 × **54** | lacuna 20 → **32** |
| skills no índice de contexto | 151 | **183** | 1,21× |
| `project-context` × "recent git log" | 18/18 afirmam, skill = 1 | **19/19** afirmam, skill = **0** | lacuna total |
| banner verbatim | 30 de 47 | **35 de 54** | 1,17× |
| `plan-mode` × `orchestration` | 7 agentes + 19 comandos | **8 + 36**; skill 270 linhas | 26 → **44** |
| rota do `orchestrator` | 10 de 42 | **8 de 54** | 24% → **15%** |
| `canonical-facts` × third-party | 285 | **287** | 1,01× |
| tabela § Untrusted duplicada | 371 linhas | **374**, órfão em `:314` | persiste |
| `interaction_mode` ungated | — | **55** ocorrências em `commands.json`, 0 gates | persiste |

Cinco fingerprints foram **re-ancorados** (alvo vivo, linha obsoleta) — ver
`00-guardiao-verificacao.md`.

---

## Achados originais por eixo

| Eixo | Originais |
|---|---|
| A — Agnosticismo de stack | **0** (131 hits → 6 candidatos → 0 violações) — 8º zero em 9 passes |
| B — Referências e consistência | **0** (185 de 185 referências resolvem; 4 helpers limpos) |
| C — Fluxos, comandos e automação | **1** (HIGH) |
| D — Agentes e skills | **0** |
| E — Economia de tokens | **0** (candidato único fundido no Eixo C) |
| **Total** | **1** |

### Severidade

| Severidade | N |
|---|---|
| HIGH | **1** |
| MEDIUM-HIGH | 0 |
| MEDIUM | 0 |
| LOW-MEDIUM | 0 |
| LOW | 0 |

### Os 3 achados mais graves

Há **um** achado original neste pass, então a lista honesta tem um item; os dois seguintes são as
divergências da Fase 1, não descobertas.

1. **HIGH — `gov-phase0-index-read-window-fixed-at-120-while-preamble-grows-per-pass`.** A janela
   `sed -n '1,120p'` da Fase 0 está saturada: a legenda de status termina em `:120` e a escrita
   mandatada deste pass a empurra para fora. O pass seguinte monta o Modo Guardião sem as
   definições de `⚠️`, `🟢` e `↩️`, e sem sinal de que faltou metade da política.
2. **🟡 (Fase 1) — a dispensa de `auto-github-actions-pinned-to-mutable-major-tags` venceu no dia em
   que a marca foi posta.** O Dependabot que a recomendação exigia como pré-condição entrou na mesma
   janela de 2026-10-02; 15 ações seguem em tag mutável 63 dias depois, e os comentários de dívida
   foram removidos sem que o pin acontecesse.
3. **⚰️ + medição (Fase 1b) — a cópia instalada em `.dev-team-agents/` divergiu 5× mais.** De "58 de
   664 arquivos divergem, 16 sem contrapartida" para **290 entradas divergentes e 150 arquivos de
   `scripts/` sem contrapartida** (438 na fonte × 288 na cópia). É o que os symlinks de `.claude/`
   resolvem, e segue sem gate.

---

## Descartados por duplicação

8 descartes e 11 premissas refutadas pela evidência própria, de 9 candidatos avaliados.

| Candidato | Porta | Contra o quê |
|---|---|---|
| `devops-specialist` declara "Primary: Docker" e seu DoD condiciona Terraform mas não Docker | **3** (3 de 3 atributos) | `agent-devops-specialist-core-expertise-declares-primary-docker-and-done-checklist-gates-on-docker-terraform-contradicting-own-never-name-a-product-rule` (arquivo morto) |
| `commands/audit.md:48` sobe stack Docker sem gate de compose | **3** | `flow-audit-step2-unconditional-docker-stack-ignores-isolate-pref-compose-gate` (arquivo morto) |
| `audit.md:118,120` nomeia Redis/CDN/Docker dentro de instrução de spawn | **3** | `flow-audit-command-devops-analysis-prompt-names-redis-cdn-docker-inside-spawn-instruction` (arquivo morto) |
| `product-analyst` condiciona infra isolada em Docker com sonda inline | **5** (conjunto aberto) | `agent-product-analyst-step6-gates-isolated-infra-on-docker-and-inlines-compose-probe` |
| Ancorar `pip`/`react`/`express`/`nest`/`rspec` com `\b` no regex semente | **1 e 4** | **terceira rejeição** — já descartado em 2026-10-02 e 2026-11-07 (`_index.md:490`) |
| `CLAUDE.md` em 613 linhas cruzando o aviso de 600 | **5** | medição já aberta (602 em 2026-11-21) |
| 4 agentes em 210-211 contra `AGENT_LIMIT=211` | **5** | medição já aberta; `frontend-developer` 211 → 210 é melhora |
| Custo de 16.121 B de prosa da tabela Estatísticas por 606 B de legenda (Eixo E) | **3** — **fusão cross-eixo** | fundido no achado HIGH do Eixo C: mesmo alvo, remediação sobreposta |

### Premissas refutadas pela evidência própria — 11

1. Conjunto verificável = 8 → **7**; a oitava é falso positivo de marcador na descrição.
2. `plugins/.DS_Store` rastreado e embarcado via `KEEP_ROOT` → gitignored (`.gitignore:3`), não rastreado.
3. `emil-design-eng/SKILL.md` com 684 linhas passando em silêncio pelo `SKILL_LIMIT=500` → exclusão
   explícita e documentada em `size-limits.sh:66-67`.
4. Os 6 hooks novos de autopilot órfãos → todos ligados (`stop.sh:62` SUBSCRIPT_RE,
   `session-start.sh:392`, `hooks.py:70`, `.codex/hooks.json:117`, plugin opencode `:35`), com ADR,
   docs em 4 arquivos e 2 arquivos de teste.
5. `stop/98-autopilot-continue.sh` fora do `SUBSCRIPT_RE` → casa `^[0-9]{2}[a-z]?-…`.
6. `scripts/lib/devteam/model_pricing.py` embarcado sem versionamento → rastreado na fonte.
7. `backend-reviewer.md:170` acopla PHP no template de saída → o template rotaciona
   `.go`/`.php`/`.py`/`.rb` de propósito; agnóstico por amplitude.
8. `templates/SKILL.md` é template referenciado e ausente → artefato do regex; o caminho real é
   `skills/shared/docs-templates/SKILL.md`.
9. `database-specialist.md:83` acopla PostgreSQL em § Schema Design Principles → produto como
   qualificador de um *tier*, decisão por escala, delegada a skill.
10. 21 de 26 specs sem `-contract.md` → por design, `spec-gate/SKILL.md:18` ("only when the gate fires").
11. `99a-plugins.sh` órfão depois da remoção do graphify → genérico por design, "Names no plugin"
    (`:2-3`); capacidade ociosa não é defeito.

---

## Gates

Rodados após a atualização do banco:

```
$ bash helpers/check-fingerprint-uniqueness.sh
✓ All 343 fingerprint slugs are unique across 2 bank file(s).

$ bash helpers/archive-index.sh --dry-run
✓ No entries older than 90 days (cutoff 2026-09-06) in docs/reports/_index.md.
```

Nenhuma seção com mais de 90 dias, logo a rotação **não** foi executada neste pass — a seção mais
antiga em `_index.md` é a de 2026-09-11, cinco dias dentro do corte. O conjunto verificável
continuará em 7 até que ela saia, momento em que a perda de marcas ✅ registrada em 2026-11-28
volta a acontecer.

Os quatro helpers do Eixo B (`orphan-skill-scan.sh`, `orphan-template-scan.sh`, `agent-lint.sh`,
`size-limits.sh`) foram rodados e estão em `02-referencias-e-consistencia.md`: todos `clean ✓`, com
um aviso não bloqueante (`CLAUDE.md: 613 lines`, limiar 600, falha em 700).
