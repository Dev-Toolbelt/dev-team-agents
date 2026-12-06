# Eixo B — Referências e consistência — 2026-12-05

## Resultado: nenhum achado original neste eixo

Segundo zero consecutivo (2026-11-28, 2026-12-05).

## Medições

### Referências de skill: 185 de 185 resolvem

```
grep -rhoE 'skills/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(/references)?/[A-Za-z0-9_.-]+\.md' \
  agents/ commands/ CLAUDE.md CLAUDE-md/ docs/*.md | sort -u   → 185
```

Cada uma testada com `[ -f "$r" ]`. **0 ausentes.** O conjunto cresceu de 174 (2026-11-28) para 185
sem introduzir um caminho morto — sobre um delta de 1.349 arquivos que inclui 329 arquivos em
`.dev-team-agents/skills` e 24 em `skills/shared`.

### Skills órfãs, lint de agente, limites de tamanho, templates órfãos

| Helper | Saída |
|---|---|
| `helpers/orphan-skill-scan.sh` | `orphan-skill-scan: clean ✓` |
| `helpers/orphan-template-scan.sh` | `orphan-template-scan: clean ✓` |
| `helpers/agent-lint.sh` | `agent-lint: clean ✓` |
| `helpers/size-limits.sh` | `clean ✓` com **1 aviso**: `CLAUDE.md: 613 lines (warning threshold: 600, fails at 700)` |

O aviso do `CLAUDE.md` não é achado novo: o cruzamento do limiar de 600 já está registrado no
conjunto aberto (medido em 602 em 2026-11-21, **613** agora — ver a tabela "mediram pior" da Fase 1b).

### `name:` × basename, e nomes duplicados entre categorias

183 `SKILL.md` varridos comparando o `name:` do frontmatter com o basename do diretório:
**0 divergências**. `find skills -name SKILL.md | awk -F/ '{print $NF}' | sort | uniq -d`:
**0 nomes duplicados** entre categorias.

### Templates referenciados por caminho

11 referências únicas a `templates/*`, todas resolvem. A única aparente ausência — `templates/SKILL.md`
— é artefato do próprio regex: a referência real é
`skills/shared/docs-templates/SKILL.md` (`agents/setup-assistant.md:132`, `commands/setup.md:25`),
e o padrão capturou a cauda. **Premissa refutada pela evidência própria.**

### Contagens documentadas × árvore real

| Claim | Onde | Real | Estado |
|---|---|---|---|
| "18 agents" | `README.md:15,319`, `docs/install-codex.md:15`, `docs/install-opencode.md:13` | **19** (`ls agents/*.md`) | registrado — `docs-sync-agent-reference-omits-orchestrator-and-18-agent-count-claims` |
| "22 `/devteam:<name>` command keys" | `docs/install-opencode.md:13` | **54** | registrado — `docs-sync-install-opencode-claims-22-command-keys-while-renderer-emits-42`, lacuna 20 → **32** |
| `commands.json` keys × arquivos em `commands/` | `scripts/lib/commands.json` | **54 = 54** | consistente |

### A superfície `autopilot`: premissa refutada

Seis scripts de hook novos entraram neste delta
(`scripts/hooks/user-prompt-submit/06-autopilot.sh`,
`post-tool-use/06-autopilot-consent.sh`, `pre-tool-use/05b-autopilot-guard.sh`,
`stop/98-autopilot-continue.sh`, e os dois chamados diretamente `scripts/hooks/autopilot-permission.sh`
e `scripts/hooks/autopilot-prime.sh`), o padrão exato que o banco já pegou como hook órfão em
outros passes. **Todos os seis estão ligados:**

- `stop/98-autopilot-continue.sh` casa o `SUBSCRIPT_RE` do dispatcher —
  `scripts/hooks/stop.sh:62`, "`SUBSCRIPT_RE='^[0-9]{2}[a-z]?-[a-z0-9]([a-z0-9-]*[a-z0-9])?\.sh$'`".
- `autopilot-prime.sh` é chamado em `scripts/hooks/session-start.sh:392` —
  "`_ss_ap="$(printf '%s' "${_SS_PAYLOAD:-}" | bash "${SCRIPT_DIR}/autopilot-prime.sh" 2>/dev/null)"`".
- `autopilot-permission.sh` está registrado para os três providers:
  `scripts/lib/devteam/hooks.py:70` (`("PermissionRequest", "autopilot-permission.sh")`) para Claude
  Code, `.codex/hooks.json:117` para Codex, e `opencode/plugin/dev-team-agents.ts:35`
  (`permission.ask`) para opencode.
- `scripts/hooks/session-waiting.sh:39-40` carrega `lib/autopilot.sh` e silencia sob run ativo.
- Documentado em `docs/development/adrs/0089-…md:7` (que lista os 24 arquivos afetados),
  `docs/providers.md:220-225`, `CLAUDE-md/hooks.md:136`, `CLAUDE-md/cli.md:252`.
- Coberto por `tests/test_autopilot_cli.py` e `tests/test_autopilot_hooks.py`, e
  `tests/devteam_support.py:182` o inclui na lista de hooks esperados.

`scripts/lib/devteam/model_pricing.py`, que aparece como não rastreado em `.dev-team-agents/`, **é
rastreado na fonte** (`git ls-files scripts/lib/devteam/model_pricing.py` → presente). A cópia em
`.dev-team-agents/` é o espelho instalado não commitado, ou seja o achado aberto
`gov-committed-install-copy-stale-vs-source-no-gate`, não um arquivo novo sem versionamento.

### `plugins/`: zero menções no banco, e ainda assim nada a reportar

`grep -c 'plugins/' docs/reports/_index.md` → **0**, com 14 arquivos no delta (a troca
graphify → codegraph de `bd959c6`). Território virgem, varrido:

- `helpers/plugin-lint.sh` **é** executado, e de forma bloqueante:
  `.github/scripts/ci/01-lint.sh:70` — "`blocking "plugin-lint" bash helpers/plugin-lint.sh`"; tem
  self-test em `tests/test_plugin_lint.py`.
- **Premissa refutada:** `plugins/.DS_Store` existe no disco e `plugins/` está em `KEEP_ROOT`
  (`scripts/install.sh:463`), o que sugeria um artefato do Finder embarcado em todo projeto
  instalado. `git ls-files | grep -i DS_Store` sai **vazio** e
  `git check-ignore -v plugins/.DS_Store` devolve `.gitignore:3:.DS_Store`. Não é rastreado, não
  entra no tarball.
- **Premissa refutada:** `scripts/hooks/stop/99a-archive…`/`99a-plugins.sh` roda o hook `stop` de
  cada plugin habilitado, e `graphify` era o único plugin com `hooks/stop.sh` (removido em
  `bd959c6`); `codegraph` só traz `hooks/pre-tool-use.sh`. O sub-script ficou sem consumidor atual,
  mas é genérico por design — `99a-plugins.sh:2-3` declara "Names no plugin - the hook path comes
  from each plugin's manifest" — e um plugin futuro o usa sem mudança. Capacidade ociosa não é
  defeito.

### `docs/specs`: pareamento spec/contract é por design

26 arquivos, **5** com `-contract.md`, **0 contracts órfãos**. Parecia convenção aplicada de forma
desigual; `skills/shared/spec-gate/SKILL.md:18` refuta: "`└── <feature>-contract.md   ← technical
contract (software-architect, **only when the gate fires**)`". **Premissa refutada pela evidência
própria.**

### Divergência `CLAUDE.md` / `README.md` / `README.pt-BR.md` / `docs/*.md` × árvore

As divergências encontradas são as já registradas (contagem de agentes nos dois idiomas, chaves de
comando do opencode, a árvore de `CLAUDE-md/file-structure.md` sem gate —
`auto-no-gate-validates-claude-md-file-structure-tree-against-real-tree-four-recurrences-each-discarded-as-duplicate`,
cuja quarta recorrência o banco registra justamente como descartada). Nenhuma divergência nova
sobreviveu às portas.
