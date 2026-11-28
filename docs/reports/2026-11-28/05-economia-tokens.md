# Eixo E — Economia de tokens

**Data:** 2026-11-28 · **Baseline:** `HEAD` = `efcce59`

**1 achado original** (1 MEDIUM).

---

## MEDIUM

### A frase verbatim do run-banner está em 30 comandos, 11,5 KB, com a casa canônica já escrita

- **Fingerprint:** `token-run-banner-sentence-verbatim-in-30-commands-11-5kb`
- **Alvo:** `skills/architecture/orchestration/SKILL.md`
- **Evidência:**
  - A casa canônica existe e é um blockquote:
    `skills/architecture/orchestration/SKILL.md:303-304` — "`> Before your last paragraph, emit your
    run-banner table under **Ran on:** exactly as defined in / > your agent file's \`<!-- run-banner -->\`
    block — this is not optional. Then close with a concise …`", sob
    `### 3. Evidence — every claimed spawn carries its returned run banner` (`:185`).
  - A mesma frase, **384 bytes**, aparece verbatim em **30 dos 47** comandos, uma vez cada,
    somando **11.520 bytes**: `adr`, `architect`, `audit`, `backend`, `brand`, `brief`, `dba`,
    `design-system`, `design`, `devops`, `docs`, `fix`, `frontend`, `fullstack`, `layout`, `learn`,
    `mobile`, `plan`, `pr`, `qa`, `refactor`, `relayout`, `release-qa`, `review`, `security`, `seo`,
    `setup`, `spec`, `sprint`, `tester`.
  - Exemplo literal, `commands/brand.md:17` — "`The Task spawn prompt below MUST end with, verbatim:
    "Before your last paragraph, emit your run-banner table under **Ran on:** exactly as defined in
    your agent file's \`<!-- run-banner -->\` block — this is not optional. …"`"
  - Dos 30, **8 citam a skill de orquestração em prosa** (`architect`, `brand`, `brief`,
    `design-system`, `layout`, `release-qa`, `spec`, `sprint`) e **nenhum a carrega**; os outros 22
    nem a citam. Os 19 agentes do roster já carregam o bloco `<!-- run-banner -->` que a frase
    manda emitir (`git grep -lc run-banner HEAD -- agents/` → 19).
- **Problema:** a frase é instrução de contrato de spawn, com casa canônica declarada e escrita em
  `orchestration` § Spawn Integrity check 3, e os comandos a copiam inteira em vez de apontar para
  ela. É duplicação pura: 30 cópias idênticas de 384 B onde o ponteiro cabe em uma linha.
- **Por que importa:** 11.520 B — ~2.900 tokens — pagos integralmente, porque todo arquivo de
  comando é lido inteiro na invocação. Nos fluxos que invocam comando dentro de comando o custo se
  acumula no mesmo turno: `commands/sync-rules.md:55,57` roda as etapas de `commands/rule.md`,
  `commands/merge.md:83` roda o fluxo de `commands/learn.md`, `commands/update.md:169` roda o de
  `commands/health-check.md`, e `commands/briefing.md:16` roda o de `commands/plan.md` — cada par
  paga a frase duas vezes. E por ser verbatim e não derivada, uma mudança no contrato de banner
  exige 30 edições coordenadas; a cópia é hoje a única razão pela qual o contrato chega ao
  sub-agente, já que nenhum comando carrega a skill que o define.
- **Proposta:** trocar as 30 cópias por uma linha única — "encerre o prompt de spawn com a frase de
  `skills/architecture/orchestration/SKILL.md` § Spawn Integrity, check 3, verbatim" — e, para que a
  linha seja executável, fazer os comandos que spawnam carregarem a skill (o que o fingerprint pai
  já pede) ou mover a frase para um arquivo pequeno de `references/` que o comando leia.
- **Impacto positivo:** 11.520 B → ~2.700 B (30 × ~90 B): **−8,8 KB / ~2.200 tokens** no conjunto
  `commands/`, e uma só definição do contrato de banner em vez de 30 cópias a manter em sincronia.
- **Impacto negativo / risco:** real e grande. Hoje a frase chega ao sub-agente sem nenhuma leitura
  extra; trocá-la por ponteiro adiciona uma leitura por invocação de comando — se o ponteiro mandar
  carregar `orchestration/SKILL.md` (377+ linhas, já registrada como grande demais em
  `token-orchestration-skill-377-lines-138-conditional-path-only-no-references-dir`), a troca é
  **negativa**: economiza 384 B e paga uma skill inteira. A proposta só fecha positiva pela segunda
  via (arquivo de `references/` pequeno). Há ainda o risco de regressão de comportamento: a frase
  precisa ser emitida *verbatim* para que o check 3 reconheça o banner, e um ponteiro introduz a
  chance de o agente parafrasear — hoje a cópia literal elimina essa chance.
- **Esforço:** Médio
- **Refina:** `skill-orchestration-spawn-integrity-unreachable-from-devteam-commands`

  O pai (2026-08-14, arquivado, aberto) diz que **zero** dos então 34 comandos carrega a skill de
  orquestração e que os checks 1–5 alcançam 1 das ~16 superfícies que dão spawn. Sub-escopo
  estritamente contido e não descrito: **um dos cinco checks — o check 3 — já alcança 30 superfícies,
  por cópia verbatim de 384 B, a 11,5 KB de custo.** O pai mede ausência de alcance; este achado mede
  o alcance que existe e o preço que ele cobra. A re-medição do pai está em
  `00-guardiao-verificacao.md`: 0 → 8 comandos agora o citam em prosa, nenhum o carrega.

---

## Verificações sem achado quantificável

- **Skill sempre-carregada que poderia ser condicional:** as três skills novas do delta
  (`brand-design-system`, `layout-flow-proposals`, `client-briefing`) já são carregadas por gate de
  comando e já têm `references/` com carga condicional. Nenhum achado.
- **Leitura de arquivo inteiro onde `grep`/`head` bastaria:** o caso aberto de maior custo
  (`token-wiki-retrieval-index-13-7kb-read-whole-by-18-agents-with-no-cap`) **mediu pior**:
  `docs/wiki/README.md` passou de 27.768 B para **29.148 B**, 2,1× o registro original. Re-medição,
  não achado novo — Porta 5.
- **Output verboso de comando:** os quatro helpers do Eixo B (`orphan-skill-scan`,
  `orphan-template-scan`, `agent-lint`, `size-limits`) devolvem uma linha cada em caminho limpo.
  Nenhum achado.

---

## Candidatos descartados neste eixo

| Candidato | Porta |
|---|---|
| Bloco PLAN GATE em 22 comandos, 13.561 B | **Porta 4 → promovido no Eixo D**: o eixo da divergência de conteúdo (oito variantes, cláusula de relay ausente em 15) é mais grave que o do custo; registrado uma vez, em D, não duas |
| `skills/design/seo-optimization/SKILL.md` 25.107 B carregada em 3 gates de spawn para ler 1.168 B | **Porta 5** → `token-seo-detection-signals-costs-25kb-skill-load-at-three-spawn-gates` (aberto); re-verificado, byte-idêntico |
| `docs/wiki/README.md` 29.148 B lida inteira | **Porta 5** → `token-wiki-retrieval-index-13-7kb-read-whole-by-18-agents-with-no-cap` (aberto) |
| `skills/shared/interaction-patterns/SKILL.md` carregada por todos os comandos novos na primeira linha | **Porta 3** → `token-interaction-patterns-209-lines-loaded-unconditionally-by-24-commands-and-2-agents-…` (arquivado, aberto): mesmo alvo, mesma causa, mesma remediação; os 5 comandos novos só aumentam o multiplicador de 24 para 29 |
| Frase de fechamento `docs-sync` duplicada — enquadramento alternativo do achado do run-banner | **Porta 3** → `token-docs-sync-closing-directive-after-completing-any-task-duplicated-verbatim-across-twelve-agents-no-single-source` (arquivado): coincide em causa e remediação, **difere em alvo** (12 agentes, outra diretiva) → 2 de 3 contra o enquadramento alternativo, 1 de 3 contra o achado registrado, que é ancorado em `orchestration` § Spawn Integrity |
