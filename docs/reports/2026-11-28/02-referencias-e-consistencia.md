# Eixo B — Referências e consistência

**Data:** 2026-11-28 · **Baseline:** `HEAD` = `efcce59`

## Resultado

**Nenhum achado original neste eixo.** As seis verificações mecânicas do eixo fecharam limpas ou
devolveram apenas divergências já registradas e abertas.

---

## O que foi verificado

### 1. Skills referenciadas por agentes e comandos que não existem no caminho citado

```
git grep -ohE 'skills/[a-z0-9-]+/[a-z0-9-]+/(SKILL\.md|references/[a-z0-9.-]+\.md)' HEAD -- commands/ agents/
```

**174 referências distintas, 174 resolvem no `HEAD`** (`git cat-file -e HEAD:<path>` em cada).
Zero caminhos mortos. Inclui as referências novas do delta:
`skills/design/brand-design-system/SKILL.md`, `skills/design/layout-flow-proposals/SKILL.md`,
`skills/shared/client-briefing/SKILL.md` e
`skills/mobile/store-submission-compliance/SKILL.md`.

### 2. Skills órfãs

`bash helpers/orphan-skill-scan.sh` → **`orphan-skill-scan: clean ✓`**

O gate passa, mas o passe registra que ele passa com um parser que ainda sobre-captura:
`auto-orphan-skill-scan-user-invocable-parser-overruns-into-next-table` segue aberto e
reproduzindo (ver `00-guardiao-verificacao.md`). O "clean" é verdadeiro para órfãos reais e
otimista por duas skills que ficam isentas.

### 3. `name:` divergente do basename; nomes duplicados entre categorias

`bash helpers/agent-lint.sh` → **`agent-lint: clean ✓`** (cobre frontmatter, roster, tiers,
plan-mode mirroring, untrusted-content e os demais checks do helper).

### 4. Templates referenciados por caminho que não resolve

`bash helpers/orphan-template-scan.sh` → **`orphan-template-scan: clean ✓`**

Verificação independente: todas as referências `templates/<x>.md` em `commands/`, `agents/`,
`skills/`, `CLAUDE.md` e `CLAUDE-md/` resolvem no `HEAD`. Zero quebras.

### 5. Limites de tamanho

`bash helpers/size-limits.sh` → **`size-limits: clean ✓`**, com um aviso advisory:

```
⚠ CLAUDE.md: 603 lines (warning threshold: 600, fails at 700)
```

`CLAUDE.md` passou de 602 (2026-11-21) para **603** linhas — um cruzamento de limiar que o pass
anterior já registrou e que não acelerou.

### 6. Divergência entre `CLAUDE.md` / `README.md` / `README.pt-BR.md` / `CLAUDE-md/*` e a árvore real

| Superfície | Comandos na tabela | Árvore (`commands/*.md`) | Ausentes |
|---|---|---|---|
| `CLAUDE-md/commands.md` | **47** | 47 | — |
| `README.md` | 45 | 47 | `install`, `down` |
| `README.pt-BR.md` | 45 | 47 | `install`, `down` |

Os cinco comandos novos do delta (`brief`, `brand`, `briefing`, `design-system`, `layout`) **entraram
nas três superfícies e em `scripts/lib/commands.json`** no mesmo delta, com `tier`, `agent`,
`description`, `plan_gate`, `interaction_mode` e `related` preenchidos. As duas ausências são
anteriores e estão registradas em
`docs-sync-readme-command-table-omits-devteam-install-in-both-languages` (aberto; o pass de
2026-11-21 já anotou a 2ª ausência) — **Porta 5**.

Chaves de documento usadas pelos comandos novos, todas presentes em
`scripts/lib/doc-layouts.json`: `client-briefing`, `brand-guide`, `design-system`,
`design-system-full`, `layout-proposals`. `scripts/doc-path.sh` existe no `HEAD`.

---

## Candidatos descartados

| Candidato | Porta |
|---|---|
| `CLAUDE-md/preferences.md:48` omite o par `docs/user-preferences{,.pt-BR}.md` do registro de espelhos e inventa uma "`README.md` worktree table" | **Porta 5** → `docs-sync-preferences-retire-checklist-restates-mirror-list-omits-docs-pair-and-invents-readme-row` (aberto) |
| `README.md` / `README.pt-BR.md` omitem `install` e `down` da tabela de comandos | **Porta 5** → `docs-sync-readme-command-table-omits-devteam-install-in-both-languages` (aberto) |
| `CLAUDE-md/commands.md:38` descreve `/devteam:security` sem o FULL AUDIT MODE | **Porta 5** → `docs-sync-commands-md-security-row-omits-full-audit-mode-spawns` (aberto) |
| `CLAUDE-md/commands.md:69` diz "All seven" contra os nove de `commands.json` | **Porta 5** → `flow-claude-md-no-agent-command-list-says-seven-omits-push-and-merge` (🔴, aberto) |

---

## Premissas refutadas pela própria evidência

1. **"`commands/briefing.md:16` referencia `commands/plan.md`, um caminho que não existe no projeto
   instalado."** Existe: `scripts/install.sh:400` tem `commands` em
   `KEEP_ROOT=(agents scripts skills templates commands plugins)`, logo `commands/` chega ao projeto
   instalado. E o padrão é a convenção estabelecida, não uma exceção de `briefing.md`: oito
   comandos apontam para um irmão pelo caminho de fonte (`audit.md:180`, `learn.md:174`,
   `merge.md:83`, `pr.md:112`, `refactor.md:162`, `sprint.md:92`, `sync-rules.md:55,57`,
   `update.md:169`).
2. **"`commands/brand.md` resolve um doc `design-system` que não é chave de layout."** É chave:
   `scripts/lib/doc-layouts.json` traz `design-system` **e** `design-system-full` como chaves
   distintas, com `owns` separados — a segunda descrita como "a derived snapshot when design-system
   and brand-guide exist".
3. **"Os cinco comandos novos ficaram fora de alguma superfície de registro."** Ficaram fora de
   nenhuma: `commands.json`, `CLAUDE-md/commands.md`, `README.md` e `README.pt-BR.md` têm os cinco.
4. **"Alguma skill nova do delta ficou órfã."** Nenhuma: `orphan-skill-scan` limpo, e as três skills
   novas são carregadas por comando (`brand-design-system` ← `brand`/`design-system`,
   `layout-flow-proposals` ← `layout`, `store-submission-compliance` ← `mobile-developer` e as
   quatro skills de stack mobile).
