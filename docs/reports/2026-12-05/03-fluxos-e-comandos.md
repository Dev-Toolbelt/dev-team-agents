# Eixo C — Fluxos, comandos e automação — 2026-12-05

**1 achado original.** É o achado principal do pass.

---

## HIGH

### A janela de leitura da Fase 0 está fixada em 120 linhas e o preâmbulo que ela lê acabou de alcançá-la — a legenda de status sai do alcance no próximo pass

- **Fingerprint:** `gov-phase0-index-read-window-fixed-at-120-while-preamble-grows-per-pass`
- **Alvo:** `docs/reports/_prompt-auditoria.md`, `docs/reports/_index.md`
- **Evidência:**

  `docs/reports/_prompt-auditoria.md` § FASE 0 fixa a janela por número de linha:

  ```
  sed -n '1,120p' docs/reports/_index.md           # preâmbulo, convenção, Estatísticas, legend
  ```

  No `HEAD` `94e3261`, o bloco de legenda termina **exatamente na linha 120**:

  ```
  113     ✅ Executed    — implemented; do not re-propose
  114     ⚠️ Partial     — partially addressed; re-propose only the pending sub-scope
  115     ↩️ Reverted    — implemented then deliberately reverted; do not re-propose
  116     🟢 Resolved    — resolved by a related change
  117     (no marker)   — registered, not yet implemented
  118
  119   All 131 entries below are unmarked: they were re-verified as reproducing at HEAD 7f85ed7.
  120 -->
  ```

  `sed -n '1,120p' docs/reports/_index.md | tail -1` devolve `-->`. A janela cabe com **zero**
  linhas de folga.

  A posição dessa linha ao longo do histórico de `_index.md`, medida com
  `git show <sha>:docs/reports/_index.md | grep -n '^-->'`:

  | Data | sha | Linha do `-->` |
  |---|---|---|
  | 2026-10-02 | `68cd420` | 109 |
  | 2026-10-02 | `758b6ff` | 110 |
  | 2026-10-10 | `8a4e8e7` | 111 |
  | 2026-10-18 | `0adf3e5` | 112 |
  | 2026-10-26 | `0584fc1` | 114 |
  | 2026-11-09 | `dbf1084` | 116 |
  | 2026-11-15 | `cf343e6` | 117 |
  | 2026-11-21 | `ae10d32` | 119 |
  | 2026-11-28 | `408853e` | **120** |
  | 2026-12-04 | `24a4321` | **120** |

  **+11 linhas em 12 passes**, monotônico, ~1,0 linha por pass (dois passes somaram 2, porque a
  linha da tabela veio acompanhada de uma linha em branco — ver `_index.md:65,67,71` e as linhas
  em branco entre as rows de 2026-10-24 e 2026-11-07).

  O motor do crescimento é mandatado pelo mesmo prompt. § Atualização do banco, item 2: "**Atualize
  a tabela Estatísticas com a linha do dia**". A tabela ocupa `_index.md:45-78` e **16.121 dos
  20.685 bytes** que a janela de 120 linhas entrega — as rows mais longas têm 1.999, 1.893 e 1.784
  bytes cada, uma por pass.

- **Problema:** a Fase 0 lê o preâmbulo por *offset* fixo enquanto o prompt obriga o preâmbulo a
  crescer um pouco a cada pass, acima da região que a janela precisa alcançar. A legenda de status
  é a **última** coisa dentro da janela, logo é a primeira a cair. A linha da tabela que este pass
  escreve empurra `-->` para 121 ou 122.
- **Por que importa:** as primeiras linhas a sair do alcance são, de baixo para cima, `-->`, a
  linha "All 131 entries below are unmarked", a linha em branco, e então `(no marker)`, `🟢 Resolved`,
  `↩️ Reverted`, `⚠️ Partial`, `✅ Executed` — **precisamente as definições que constituem o
  conjunto de exclusão e o conjunto verificável** da própria Fase 0. Um pass que leia a janela
  truncada monta o Modo Guardião sem saber o que `⚠️ Partial` autoriza (re-propor só o sub-escopo
  pendente) nem o que `🟢` e `↩️` proíbem. O prompt não tem um segundo ponto onde essas definições
  apareçam: § FASE 0 as obtém daí, e o bloco de instrução para o agente de pesquisa
  (`_index.md:97-104`) fica **acima** da legenda, logo sobrevive — o que é pior, porque o pass
  seguinte lê metade da política e não tem sinal de que faltou metade. `sed` não avisa quando a
  janela termina no meio de um bloco.

  **Confirmado dentro deste próprio pass.** Depois de escrever a row de Estatísticas de 2026-12-05,
  `grep -n '^-->' docs/reports/_index.md` devolve **121**, e
  `sed -n '1,120p' docs/reports/_index.md | tail -1` devolve agora a linha "All 131 entries below
  are unmarked…". O terminador do comentário **já está fora da janela**: a Fase 0 passou a entregar
  um bloco `<!-- … -->` sem fechamento. A legenda em si (`:114-118`) ainda está dentro, com 3 a 4
  linhas de folga; mantido o ritmo medido de ~1 linha/pass, a ordem de queda é a linha "All 131
  entries" no próximo pass, depois a linha em branco, depois `(no marker)`, `🟢 Resolved`,
  `↩️ Reverted`, `⚠️ Partial` e `✅ Executed`. Ou seja: o sintoma começou agora, a perda das
  definições começa em ~3 passes e se completa em ~8. A proposta abaixo precisa entrar antes disso.

  A falha é determinística e datada, e a escrita que a disparou é a que **este** pass é obrigado a
  fazer. Não há gate — `helpers/check-fingerprint-uniqueness.sh`,
  `helpers/archive-index.sh` e `scripts/hooks/stop/03g-index-lint.sh` validam slugs, rotação e
  forma de linha; nenhum compara a posição da legenda com o literal `120` do prompt. O literal
  também não é derivado: é um número escrito à mão num arquivo diferente daquele que ele mede.

  A rotação não salva: `helpers/archive-index.sh` move **seções de fingerprint** (abaixo da linha
  106), nunca a tabela Estatísticas. O arquivo encolheu de 726 para 655 linhas entre `408853e` e
  `24a4321` e o `-->` ficou em 120 — confirmando que a rotação não toca o preâmbulo.

- **Proposta:** substituir o offset por uma âncora de conteúdo na Fase 0 —
  `sed -n '1,/^-->/p' docs/reports/_index.md` (ou `awk '/^## Registered Fingerprints/{exit}1'`), que
  entrega o preâmbulo inteiro independente de quanto ele cresça. Em paralelo, mover o bloco de
  legenda para **antes** de `## Statistics`, de modo que a parte normativa do preâmbulo pare de
  ficar atrás da parte que cresce.
- **Impacto positivo:** elimina uma falha determinística do pass seguinte e desacopla a política do
  Modo Guardião da taxa de crescimento da tabela. Secundariamente, torna a Fase 0 legível sem
  reajuste manual de um literal a cada ~12 passes — o número já foi reajustado implicitamente três
  vezes (109 → 120) sem que ninguém o notasse.
- **Impacto negativo / risco:** a âncora `/^-->/` passa a depender de um delimitador de comentário
  HTML dentro do `_index.md`; alguém que remova ou reposicione esse `-->` quebra a leitura de forma
  mais silenciosa que um offset errado, porque `sed -n '1,/^-->/p'` sem match imprime o **arquivo
  inteiro** — 120.099 bytes, 6× a janela atual — e a Fase 0 passaria a carregar o banco todo sem
  erro visível. A variante `awk` com `exit` no heading é mais segura nesse ponto e é a que eu
  recomendaria se apenas uma mudança for feita. Mover a legenda para antes de Estatísticas é um
  diff no arquivo que todo pass escreve, portanto conflita com qualquer pass em voo; e reordenar o
  preâmbulo invalida as referências por linha que os relatórios antigos fazem a ele (`:23-26` em
  `docs-sync-reports-index-preamble-declares-archive-index-trigger-less-while-stop-99b-dispatches-it`,
  por exemplo), que passariam a apontar para o lugar errado.
- **Esforço:** Baixo

> **Fusão cross-eixo declarada.** Havia um candidato do Eixo E com o mesmo alvo: a Fase 0 paga
> **16.121 B de prosa da tabela Estatísticas (78% dos 20.685 B da janela) para obter 606 B de
> legenda**, todo pass, e a tabela é a única região sempre-lida que cresce sem teto. Causa raiz
> diferente (prosa sem teto numa região sempre lida × offset fixo), mas a remediação se sobrepõe —
> mover a legenda para fora da sombra da tabela, ou rotacionar a tabela, resolve as duas. Dois dos
> três atributos da Porta 3 coincidem, então o candidato do Eixo E foi **fundido aqui** em vez de
> registrado, e o Eixo E fecha em zero. Registrado nos descartes.

---

## MEDIUM-HIGH, MEDIUM, LOW-MEDIUM, LOW

Nenhum achado original nestes níveis.

## Superfícies varridas sem achado

- **`autopilot` (ADR-0089), inteiramente nova neste delta.** Seis hooks, um skill, um comando, um
  módulo CLI, dois arquivos de teste. Ordem de spawn, gates e condicionais explícitas conferidos
  contra `docs/development/plan-autopilot-overnight-runs.md:95`, que enumera cada hook e seu
  contrato; a tabela de `docs/providers.md:220-225` declara o comportamento por provider **e marca
  o que não foi verificado em sessão viva** ("Deny format unverified in a live session", "Deny
  format unconfirmed") em vez de afirmar cobertura — o oposto do padrão que o Eixo B costuma pegar.
  Sem achado.
- **Dispatchers de hook.** 15 em `scripts/hooks/`, todos com consumidor. `SUBSCRIPT_RE`
  (`stop.sh:62`) casa os 18 sub-scripts de `stop/`.
- **`plugins/`** (0 menções no banco): `plugin-lint.sh` é gate bloqueante em
  `.github/scripts/ci/01-lint.sh:70`. Ver Eixo B para as duas premissas refutadas.
- **`scripts/install.sh`** (1.498 linhas, +93 no delta): a armadilha de `BASH_SOURCE` fechou neste
  delta — ver Fase 1, item 5.
