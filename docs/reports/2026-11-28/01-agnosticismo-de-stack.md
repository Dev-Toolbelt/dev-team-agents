# Eixo A — Agnosticismo de stack

**Data:** 2026-11-28 · **Baseline:** `HEAD` = `efcce59` · **Varredura integral** (não amostrada)

## Resultado

**Nenhum achado original neste eixo.** 7º zero em 8 passes.

`129 hits → 13 candidatos → 0 violações.`

---

## Varredura semente (obrigatória, antes de qualquer leitura)

```
rg -in 'laravel|symfony|django|rails|spring|express|nest|next\.js|react|vue|angular|svelte|
tailwind|bootstrap|eloquent|prisma|hibernate|sequelize|typeorm|phpunit|jest|vitest|pytest|
rspec|composer|npm|yarn|pnpm|pip|maven|gradle|docker|kubernetes|terraform|aws|gcp|azure|
mysql|postgres|mongodb|redis|php|python|ruby|golang|typescript|javascript' agents/ commands/
```

**129 hits** (contra 130 em 2026-11-14 e 2026-11-21), em 27 arquivos. Concentração:
`agents/devops-specialist.md` (24), `agents/mobile-developer.md` (12),
`agents/database-specialist.md` (12), `agents/security-specialist.md` (8),
`agents/product-analyst.md` (8), `agents/frontend-test-specialist.md` (8),
`agents/frontend-developer.md` (8), `commands/commit.md` (5), `agents/backend-developer.md` (5).

A varredura foi feita contra o `HEAD` (`git grep … HEAD --`), não contra o disco:
`agents/frontend-test-specialist.md` e `agents/qa-specialist.md` estavam modificados e não
commitados, e a contagem do disco (`rg`) coincidiu em 129 por acaso de compensação.

Cada hit recebeu o heading da seção que o contém, por extração automática do último `^#{1,4} `
acima da linha. Os `129 − 13` hits que não chegaram a candidato caíram em quatro classes, todas
descarte legítimo pela regra do eixo:

| Classe | Exemplo |
|---|---|
| Tabela de detecção (`Integration Awareness`, `Platform Auto-Detection`, `Per-engine skill load`) | `agents/database-specialist.md:65-72` — 8 linhas mapeando sinal → skill de engine |
| Lista de skills condicionais | `agents/devops-specialist.md:70-79` — 10 linhas de `arquivo existe → skills/devops/<x>/SKILL.md` |
| Bloco marcado como exemplo | `agents/code-reviewer.md:79` — "`# Examples: npm run lint, composer phpcs, ruff check ., rubocop`", dentro de fence |
| Runtime do próprio framework, não do projeto | `commands/health-check.md:51` ("Python Prerequisite"), `commands/insights.md:20` (`python3 .dev-team-agents/scripts/cli/devteam`) — ADR-0009 |

---

## Os 13 candidatos e por que nenhum virou violação

| # | Candidato | Seção | Porta que o matou |
|---|---|---|---|
| 1 | `commands/audit.md:48` — "spin up an isolated Docker stack", **sem gate de compose** | `## Step 2 — Worktree + isolated infra` | **Porta 3** → `flow-audit-step2-unconditional-docker-stack-ignores-isolate-pref-compose-gate` (arquivo, causa e remediação idênticos) |
| 2 | `commands/audit.md:118,120` — "Caching opportunities (Redis, CDN…)", "Docker/resource concerns" no prompt de spawn | `### Phase 4a — Module analysis` | **Porta 3** → `flow-audit-command-devops-analysis-prompt-names-redis-cdn-docker-inside-spawn-instruction` |
| 3 | `agents/frontend-test-specialist.md:144-156` — `jest --coverage`, `vitest run --coverage`, `sonar.javascript.lcov.reportPaths` | `## SonarQube Coverage Integration` | **Porta 1** → `agent-frontend-test-specialist-sonarqube-coverage-block-hardcodes-jest-vitest-commands-and-sonar-javascript-key-while-backend-twin-was-delegated` |
| 4 | `agents/devops-specialist.md:46-56` — "**Primary**: Docker" | `## Core Expertise` | **Porta 5** (já no conjunto aberto; descartado como tal em 2026-08-21 e 2026-08-28) |
| 5 | `agents/devops-specialist.md:134` — "`- [ ] Docker image builds cleanly`" sem condicional, ao lado de `:144-145` que condicionam Terraform | `## What to Do Before Declaring Done` | **Porta 5** (mesmo conjunto aberto) |
| 6 | `agents/database-specialist.md:83` — "RLS (default for PostgreSQL)" | `## Schema Design Principles` | **Porta 5** (já no conjunto aberto) |
| 7 | `agents/frontend-developer.md:3` — `React, Vue, Svelte, Angular`, `Blade, Twig` na frontmatter | frontmatter `description:` | **Porta 5** (já no conjunto aberto) |
| 8 | `agents/frontend-developer.md:91` — "e.g. React `useState`" | `## Server State & Data Fetching` | **Não promovido**: ilustração marcada `e.g.`, e `:96` enuncia a regra de forma agnóstica ("the framework's own effect/lifecycle primitive") |
| 9 | `agents/mobile-developer.md:152` — matriz de 5 runners | `## Routing Rules` | **Porta 5** → `agent-mobile-developer-routing-rules-restates-five-runner-matrix` |
| 10 | `agents/product-analyst.md:164-171` — gate de infra isolada em Docker + sonda inline | `## Step 6 — Sprint Generation` | **Porta 5** → `agent-product-analyst-step6-gates-isolated-infra-on-docker-and-inlines-compose-probe` |
| 11 | `commands/up.md:2-3` — `description: … (Docker, native, …)` e `argument-hint: [docker\|local]` | frontmatter | **Não promovido**: `:19` delega a definição dos modos a § Discovery Order ("`as that section defines them`"); o nome do modo não é a regra |
| 12 | `commands/mobile.md:21,28` — "React Native, Expo, Flutter, native iOS/Android" | roster de agentes / regra de roteamento de suite | **Não promovido**: roteamento por stack detectada, e `skills/mobile/*` é exceção legítima por design |
| 13 | `commands/devops.md:2,14` — "CI/CD, Docker, infra" | frontmatter `description:` e linha de roster | **Não promovido**: descrição e roster não são seção de comportamento; o acoplamento efetivo está nas skills `skills/devops/*`, exceção por design |

Dos 13, **5 morreram na Porta 5** (pertencem ao conjunto aberto — reapresentá-los é ruído, não
descoberta), **3 na Porta 1/3** contra fingerprints já registrados, e **5 não foram promovidos** por
não estarem sob seção de comportamento ou por delegarem a regra corretamente.

---

## Varredura complementar — superfície nova do delta

O delta trouxe 6 arquivos novos ou reescritos em `commands/` (`brand`, `brief`, `briefing`,
`design-system`, `layout`, `explain`) e tocou 5 em `agents/`. A varredura semente devolveu **zero
hits** nos cinco comandos novos. Uma segunda varredura, com um padrão de plataformas e ferramentas
fora da lista semente, foi aplicada a eles:

```
figma|sketch|adobe|photoshop|xd|canva|storybook|chromatic|webflow|wordpress|shopify|notion|
jira|trello|asana|clickup|slack|github|gitlab|bitbucket|vercel|netlify|cloudflare|supabase|
firebase|stripe|sendgrid|twilio
```

**Zero hits** em `commands/layout.md` (72 linhas), `commands/design-system.md` (50),
`commands/brand.md` (49), `commands/brief.md` (52), `commands/briefing.md` (24) e
`commands/explain.md` (143). Os cinco comandos de design/briefing nomeiam formatos e conceitos
(logo, tokens, tipografia, wireframe) sem nomear nenhuma ferramenta de design, e `explain.md:55`
chega a enunciar a regra agnóstica explicitamente: "a fenced block in the language and framework
detected from the repo (**never defaulting to JavaScript**)".

**A superfície autoral nova deste delta é limpa neste eixo.** Os 13 candidatos vêm todos de
arquivos anteriores ao baseline.

---

## Premissas refutadas pela própria evidência

1. **"`commands/audit.md` é um achado novo do delta."** Não é: `audit.md` não foi tocado desde
   `17bfb26`, e as duas violações reais que ele contém estão registradas desde 2026-08 (Q3).
2. **"O par `commands/up.md` / `down.md` acopla o comando a Docker."** O par define `docker` e
   `local` como *nomes de modo* resolvidos por § Discovery Order, e `CLAUDE-md/commands.md:54-55`
   registra que os comandos documentados do projeto vencem a inferência de manifesto.
3. **"`commands/brand.md` e `design-system.md` spawnam `ui-ux-designer` em 'Design Mode', um modo
   que o agente não tem."** O agente tem: `agents/ui-ux-designer.md:72` (`## Mode Detection`),
   `:76` (`**Design Mode** — when:`) e `:89` (`## Design Mode`). Contrato íntegro.
4. **"A varredura do disco e a do `HEAD` divergem por causa da árvore suja."** Divergem por arquivo,
   não no total: ambas dão 129. A leitura foi feita do `HEAD` de qualquer modo.
