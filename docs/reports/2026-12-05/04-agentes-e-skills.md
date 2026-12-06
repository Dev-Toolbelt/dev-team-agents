# Eixo D — Agentes e skills — 2026-12-05

## Resultado: nenhum achado original neste eixo

## Medições que sustentam o zero

### Limites de tamanho

`helpers/size-limits.sh` define `AGENT_LIMIT=211` (`:44`), `SKILL_LIMIT=500` (`:45`),
`COMMAND_LIMIT=200` (`:50`), e `CLAUDE_MD_WARN=600` / `CLAUDE_MD_FAIL=700` (`:88-89`).

| Superfície | Limite | Pior caso no `HEAD` |
|---|---|---|
| Agentes | 211 | `agents/product-analyst.md` = **211** (exatamente o cap); 3 outros em 210 |
| Comandos | 200 | `commands/learn.md` = 199 |
| Skills (autorais) | 500 | `skills/architecture/orchestration/SKILL.md` = **432** |
| `CLAUDE.md` | 600 (warn) | **613** — aviso disparado |

Quatro agentes a uma ou zero linhas do cap (`product-analyst` 211, `software-architect` 210,
`frontend-reviewer` 210, `frontend-developer` 210) e `commands/learn.md` a uma linha do seu.
**Descartado na Porta 5:** o conjunto aberto já registra a medição ("`product-analyst` e
`frontend-developer` em exatamente 211 = o cap") e o cruzamento do aviso do `CLAUDE.md`. Que
`frontend-developer` tenha caído de 211 para 210 é a única mudança, e é melhora.

### `skills/third-party/emil-design-eng/SKILL.md` tem 684 linhas contra um `SKILL_LIMIT` de 500 — premissa refutada

O helper reporta `clean ✓`. Parecia um gate passando em silêncio sobre a maior skill da árvore.
`helpers/size-limits.sh:66-67` refuta, com a razão escrita:

```
  # Vendored upstream content is not authored here (skills/third-party/README.md).
  [[ "$rel" == skills/third-party/* ]] && continue
```

A exclusão é explícita, documentada e consistente com o ADR-0047 e com `CLAUDE.md:164`. É a única
skill acima de 500 linhas, e é a única excluída. **Premissa refutada pela evidência própria.**

### Regra duplicada entre agentes sem casa canônica

As duplicações presentes são as já registradas e abertas: a tabela § *Untrusted Content* duplicada
dentro de `project-context/SKILL.md` (agora `:294` e separador órfão em `:314`), a frase de banner
verbatim em 35 de 54 comandos, os cinco passos de execução repetidos entre `plan-mode` e
`orchestration`, o roster de review em cinco lugares, a regra de no-AI-attribution em cinco
agentes. Todas no conjunto aberto; **Porta 5**.

### Cobertura e sobreposição

- 19 agentes, 183 skills, 54 comandos. `commands.json` tem 54 chaves — paridade exata.
- `helpers/agent-lint.sh`: `clean ✓`.
- `helpers/orphan-skill-scan.sh`: `clean ✓` — nenhuma skill sem agente ou comando que a carregue,
  sobre 183 skills (eram 151 no registro de `token-151-skills-flat-symlinked-…`).
- Nenhum `name:` divergente do basename em 183 skills; nenhum nome duplicado entre categorias.

### A skill nova do delta

`skills/shared/autopilot/SKILL.md` entrou neste delta. Carregada por `commands/autopilot.md` e
referenciada por `pre-tool-use/05b-autopilot-guard.sh` (que manda o agente aplicar sua
§ *Decision Policy*), por `skills/architecture/orchestration/SKILL.md` e por
`skills/shared/interaction-patterns/SKILL.md`, todos listados em ADR-0089 `:7`. Dentro do
`SKILL_LIMIT`, sem `references/` pendente, sem sobreposição com skill existente. Sem achado.

### Skills grandes pedindo `references/`

`orchestration` (432 linhas) e `interaction-patterns` (425) são as duas maiores autorais e as duas
seguem crescendo (377 → 391 → 402 → **432**; 209 → 318 → 404 → **425**). Ambas já estão no conjunto
aberto com fingerprints de decomposição e de custo de contexto; a medição nova entra na tabela
"mediram pior" da Fase 1b, não como achado. **Porta 5.**
