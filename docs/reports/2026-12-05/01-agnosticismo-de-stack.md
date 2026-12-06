# Eixo A — Agnosticismo de stack — 2026-12-05

**Varredura integral**, como o eixo exige. Baseline `94e3261`.

## Resultado: nenhum achado original neste eixo

**131 hits → 6 candidatos → 0 violações.** Oitavo zero em nove passes.

## Varredura semente (obrigatória, antes de qualquer leitura)

O regex semente do prompt (`_prompt-auditoria.md` § Eixo A) sobre `agents/ commands/` devolveu
**131 linhas** (129 em 2026-11-28, 130 em 2026-11-21). Distribuição:

| Arquivo | Hits |
|---|---|
| `agents/devops-specialist.md` | 24 |
| `agents/mobile-developer.md` | 12 |
| `agents/database-specialist.md` | 12 |
| `agents/security-specialist.md` | 8 |
| `agents/product-analyst.md` | 8 |
| `agents/frontend-test-specialist.md` | 8 |
| `agents/frontend-developer.md` | 8 |
| `commands/commit.md` | 5 |
| `agents/backend-developer.md` | 5 |
| outros 18 arquivos | 41 |

## Medição de método: 15 dos 131 hits são ruído lexical

Antes de triar por seção, os hits foram reclassificados por fronteira de palavra. **24 hits não
contêm nenhum termo da semente como token independente**; destes, **15 são palavras do inglês comum
que contêm um termo da semente como substring**:

| Palavra hospedeira | Termo que casa | Hits |
|---|---|---|
| `pipeline` / `pipelines` / `Pipeline` | `pip` | 9 |
| `perspective` | `rspec` | 2 |
| `reactive`, `Auto-reactivation` | `react` | 2 |
| `honest` | `nest` | 1 |
| `expressed`, `expressions` | `express` | 2 |
| `flaws` | `aws` | 2 |

Exemplos literais:
`agents/qa-specialist.md:3` — "`…from a quality assurance perspective.`" (casa `rspec`);
`agents/software-architect.md:89` — "`(Spawn Integrity check 5, Auto-reactivation …)`" (casa `react`);
`agents/devops-specialist.md:3` — "`configures CI/CD pipelines`" (casa `pip`);
`agents/frontend-developer.md:145` — "`Avoid direct DOM manipulation — prefer reactive state`" (casa `react`).

Os **9 restantes** dos 24 carregam tecnologia real num token mais longo, e portanto são hits
legítimos que a contagem por fronteira estrita rejeitaria: `PostgreSQL` ×2
(`commands/adr.md:12`, `agents/database-specialist.md:83`), `Dockerfiles` ×2
(`agents/devops-specialist.md:135,171`), `bitbucket-pipelines` ×2, `sast-pipeline`, `golangci`,
`phpcs`.

> **Esta medição não é um achado.** Ancorar o regex com `\b` já foi proposto e **descartado duas
> vezes** — nos descartes de 2026-10-02 e novamente em 2026-11-07 (`_index.md:490`: "Ancorar
> `pip`/`react`/`express`/`nest`/`rspec` com `\b` no regex semente — Portas 1 e 4"). Terceira
> rejeição registrada nos descartes deste pass. Fica aqui como calibração do denominador: quem
> comparar "131 hits" entre passes está comparando ~11,5% de ruído constante.

A metade dos falsos **negativos** da mesma semente segue aberta e registrada
(`gov-seed-scan-regex-blind-to-flutter-swift-kotlin-rn-dotnet-rust-supabase`, MEDIUM-HIGH).

## Triagem por seção: os 6 candidatos e por que os 125 caíram

Promoção exige estar **sob uma seção de comportamento**. Descartados sem promoção: 15 de ruído
lexical, mais os hits sob tabela de detecção, lista de skills condicionais, roteamento de spawn,
template de saída e bloco explicitamente rotulado `Example`.

### Os 6 candidatos

| # | Alvo | Seção | Destino |
|---|---|---|---|
| 1 | `agents/devops-specialist.md:46,48,50,52,54,56,134,135,137` | `## Core Expertise` + `## What to Do Before Declaring Done` | **Duplicata** (Porta 3) |
| 2 | `commands/audit.md:48` | `## Step 2 — Worktree + isolated infra` | **Duplicata** (Porta 3) |
| 3 | `commands/audit.md:118,120` | `### Phase 4a — Module analysis` | **Duplicata** (Porta 3) |
| 4 | `agents/product-analyst.md:148,164,165,166,168,171` | `### Design for Parallel Execution (mandatory)` | **Duplicata** (Porta 5 — conjunto aberto) |
| 5 | `agents/backend-reviewer.md:170` | `### Data Integrity` | **Premissa refutada** |
| 6 | `agents/database-specialist.md:83` | `## Schema Design Principles` | **Premissa refutada** |

### Candidato 1 — o mais forte, e já registrado

`agents/devops-specialist.md` declara a regra agnóstica e a contradiz onze linhas depois. `:128`:
"**Start small, measure, scale.** … **Never name a specific product as the answer** — pick the
tier, then the platform the project already runs". Em seguida, `## What to Do Before Declaring
Done` abre com três itens **não condicionados**:

```
- [ ] Docker image builds cleanly and runs in target environment          (:134)
- [ ] No secrets hardcoded in Dockerfiles, compose files, CI configs …    (:135)
- [ ] Container runs as non-root user (production)                        (:137)
```

enquanto o **mesmo checklist** condiciona Terraform de forma explícita:

```
- [ ] IaC state stored remotely with locking (if Terraform is in use)     (:144)
- [ ] Drift detection scheduled (if Terraform is in use)                  (:145)
```

A assimetria está dentro de uma seção só, e o próprio `## Core Expertise:48` cobre "**VPS Setup**:
Linux server from zero — hardening, Docker install, Nginx reverse proxy, SSL, Fail2Ban" — um deploy
sem container nunca satisfaz um DoD que exige que uma imagem Docker construa. `:46` ainda declara
"**Primary**: Docker".

**Descartado na Porta 3.** O pré-filtro mecânico por alvo (`grep -i 'devops-specialist'`) devolveu
7 linhas em `_index.md` e 12 em `_index-archive-2026-Q3.md`; a comparação semântica contra essas
linhas acha
`agent-devops-specialist-core-expertise-declares-primary-docker-and-done-checklist-gates-on-docker-terraform-contradicting-own-never-name-a-product-rule`
— **arquivo, causa raiz e remediação coincidem nos três atributos**, não nos dois que a porta exige.

### Candidato 2 — `commands/audit.md:48`

`## Step 2 — Worktree + isolated infra`, passo 3 sob "If **worktree** is selected": "`After
worktree creation, spin up an isolated Docker stack following the worktree's docker-isolation
references.`" Sem gate de presença de compose. É o **único** dos seis consumidores de worktree que
não condiciona: `commands/sprint.md:57` diz "with its own isolated infra **when the project uses
Docker**"; `commands/merge.md:41` "**possibly** with isolated Docker infra"; `commands/commit.md:40`
"teardown worktree + isolated Docker stack **only**"; `commands/relayout.md:43` "**if** a worktree
is set up, isolate any project-specific infra"; `agents/product-analyst.md:164` "**Gate isolated
infra on Docker.**"

**Descartado na Porta 3** —
`flow-audit-step2-unconditional-docker-stack-ignores-isolate-pref-compose-gate`, no arquivo morto.
Mesmo alvo, mesma causa, mesma remediação.

### Candidato 3 — `commands/audit.md:118,120`

Prompt de análise de módulo citando "`Caching opportunities (Redis, CDN, HTTP caching)`" e
"`Docker/resource concerns specific to the module`" dentro de uma instrução de spawn. **Descartado
na Porta 3** — `flow-audit-command-devops-analysis-prompt-names-redis-cdn-docker-inside-spawn-instruction`.

### Candidato 4 — `agents/product-analyst.md`

O gate de infra isolada em Docker com a sonda de compose inline
(`:168` — "`ls docker-compose.yml docker-compose.yaml compose.yml compose.yaml 2>/dev/null | head -1`").
**Descartado na Porta 5:** pertence ao conjunto aberto como
`agent-product-analyst-step6-gates-isolated-infra-on-docker-and-inlines-compose-probe` (MEDIUM).
Reapresentar item registrado e não implementado é ruído, não descoberta.

### Candidato 5 — premissa refutada pela evidência própria

`agents/backend-reviewer.md:170` usa `file.php:88` como placeholder no template de saída, sob
`### Data Integrity`. Parecia acoplamento PHP num contrato de saída canônico. A leitura do bloco
inteiro (`:160-175`) refuta: o template **rotaciona** linguagens de propósito — `file.go:42`
(Blocking Issues), `file.php:88` (Data Integrity), `file.py:33` (Security), `file.rb:67`
(Performance). Agnóstico por amplitude, não acoplado.

### Candidato 6 — premissa refutada pela evidência própria

`agents/database-specialist.md:83`, sob `## Schema Design Principles`: "**Multi-tenant:** RLS
(default for PostgreSQL) → schema-per-tenant (≤ few hundred tenants) → database-per-tenant (strict
compliance). Load multitenancy skill when RLS, pgvector, or `tenant_id` signals". O produto aparece
como qualificador entre parênteses de um **tier**, a decisão é por escala, e a instrução delega a
uma skill. É exatamente a forma que `devops-specialist:128` prescreve ("pick the tier, then the
platform the project already runs").

## Varredura complementar nos arquivos novos do delta

O delta tocou **9 agentes e 26 comandos** (`git diff --name-only efcce59..HEAD -- agents/ commands/`).
A varredura complementar fora da semente — `flutter|swift|kotlin|react native|dotnet|rust|supabase`,
os termos que `gov-seed-scan-regex-blind-…` nomeia — foi aplicada e os hits caem todos sob
roteamento de skill de plataforma (`agents/ui-ux-designer.md:68-70` § *Mobile Platform Design
Skills*, `agents/mobile-developer.md` § *Platform skills — two-gate routing*), exceções legítimas
por design (`skills/mobile/*`).

A superfície `autopilot`, inteiramente nova neste delta (`commands/autopilot.md`, 6 hooks,
`skills/shared/autopilot/SKILL.md`, ADR-0089), **não produziu um único hit da semente** — é
agnóstica por construção.
