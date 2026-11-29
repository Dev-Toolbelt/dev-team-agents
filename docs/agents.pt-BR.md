# Referência de Agentes

Lista completa dos agentes incluídos no Dev Team Agents, seus papéis, fases do desenvolvimento e tiers atribuídos.

---

## Como Funciona a Invocação dos Agentes

Nomear o papel funciona em todos os CLIs suportados — Claude Code (o CLI `claude`, app desktop, app web em [claude.ai/code](https://claude.ai/code), extensões de IDE), opencode e Codex CLI — porque os agentes são renderizados a partir de uma única fonte canônica por provedor.

Cada agente apresenta um plano para aprovação antes de executar qualquer coisa. Você revisa, ajusta e aprova — depois a execução começa.

---

## Time

| Agente | Papel | Fase | Tier |
|--------|-------|------|------|
| `product-analyst` | Fecha escopo, gera o backlog | DISCOVERY | `reasoning` |
| `software-architect` | Decisões de arquitetura, stack tecnológico, padrões de código | DISCOVERY + QUALITY GATE | `reasoning` |
| `backend-developer` | Implementação server-side (API + monolito) | DEVELOPMENT | `backend-exec` |
| `frontend-developer` | Implementação client-side (SPA + templates) | DEVELOPMENT | `frontend` |
| `mobile-developer` | Implementação mobile (React Native, Expo, Flutter, iOS/Android nativo) | DEVELOPMENT | `backend-exec` |
| `ui-ux-designer` | Design system, consistência visual, UX (modo duplo) | DESIGN + DEVELOPMENT | `frontend` |
| `seo-specialist` | SEO técnico/on-page, Core Web Vitals, dados estruturados, busca por IA (AEO/GEO) | DEVELOPMENT + QUALITY GATE | `frontend` |
| `database-specialist` | Schema design, otimização de queries, seleção de banco | DEVELOPMENT | `backend-exec` |
| `devops-specialist` | Docker, CI/CD, VPS, deploy em nuvem | DEVELOPMENT | `backend-exec` |
| `backend-test-specialist` | Cobertura de testes backend (condicional) | DEVELOPMENT | `repetitive` |
| `frontend-test-specialist` | Cobertura de testes frontend (condicional) | DEVELOPMENT | `frontend` |
| `code-reviewer` | Roteia para reviewer especialista com base no diff (backend / frontend / ambos) | QUALITY GATE | `backend-exec` |
| `backend-reviewer` | Review backend: contratos de API, transações, N+1, auth, jobs, SOLID | QUALITY GATE | `backend-exec` |
| `frontend-reviewer` | Review frontend: components, re-renders, a11y, bundle, estado, XSS | QUALITY GATE | `frontend` |
| `security-specialist` | OWASP, LGPD/GDPR, CVEs de dependências | QUALITY GATE | `reasoning` |
| `qa-specialist` | Validação comportamental, risco de regressão | QUALITY GATE | `backend-exec` |
| `technical-writer` | Docs de API, READMEs, runbooks, changelogs | SUPPORT | `repetitive` |
| `setup-assistant` | Setup do projeto + gerenciamento de versão | SETUP | `reasoning` |

**O tier é a fonte da verdade, não o nome do modelo.** Cada agente declara um `tier:` no frontmatter, e `scripts/lib/tiers.json` mapeia esse tier para um modelo por provedor. Os agentes também carregam uma chave `model:`, mas ela é um espelho verificado de `tiers.json[<tier>].claude` — os agentes do Claude Code são symlinkados a partir do fonte, não renderizados, então o modelo precisa estar no próprio arquivo. O `helpers/agent-lint.sh` falha em qualquer divergência.

Para o provedor Claude, o mapeamento é `reasoning` → `opus`, `backend-exec` / `frontend` → `sonnet`, `repetitive` → `haiku`. São aliases, portanto acompanham o modelo atual de cada família (em 2026-07-31: Claude Opus 5, Claude Sonnet 5, Claude Haiku 4.5). Outros provedores (opencode, Codex) mapeiam os mesmos tiers para seus próprios model ids nesse mesmo arquivo.

**Todo agente abre com um run banner** — uma tabela agente/tier/modelo/effort impressa antes de qualquer outra saída, nos três provedores. Veja `skills/shared/model-identity/SKILL.md`.

---

## Descrições dos Agentes

### `product-analyst`
Responsável pela definição do escopo e geração de backlog. Trabalha diretamente com documentos de requisitos, PRDs ou descrições brutas do usuário. Produz itens de backlog prontos para sprint sem estimativas de tempo — as sprints registram o início, o fim e o tempo gasto reais. Itera por Q&A de clarificação até que o escopo esteja 100% fechado antes de gerá-los.

### `software-architect`
Dono das decisões de arquitetura, seleção de stack tecnológico e padrões de código. Produz `architecture.md`, `tech-stack.md` e `code-standards.md`. Também atua como quality gate — revisa implementações para conformidade com as decisões estabelecidas. Cria Architecture Decision Records (ADRs) para escolhas difíceis de reverter.

### `backend-developer`
Implementa lógica server-side: REST APIs, serviços monolíticos, background jobs, autenticação e regras de negócio. Lê o contexto do projeto e os padrões de código antes de escrever qualquer código. Pergunta uma vez se deve isolar o trabalho em um git worktree. Delega cobertura de testes ao `backend-test-specialist`.

### `frontend-developer`
Implementa UI client-side: SPAs, templates server-rendered, bibliotecas de componentes. Trabalha em conjunto com `ui-ux-designer` na consistência visual. Lê o stack do projeto e o design system antes de começar. Delega cobertura de testes ao `frontend-test-specialist`.

### `mobile-developer`
Implementa features mobile em React Native, Expo, Flutter e iOS/Android nativo. Adapta-se a padrões específicos de plataforma (HIG para iOS, Material Design para Android). Agente condicional — spawned apenas quando a tarefa envolve escopo mobile.

### `ui-ux-designer`
Opera em dois modos: **modo design** (produz docs de design system, specs de componentes, fluxos de UX) e **modo development** (audita implementação contra o design system e guidelines de interface web). Condicional — spawned quando a tarefa envolve decisões visuais ou de UX.

### `seo-specialist`
Executa o quality gate de SEO: SEO técnico (sitemap, robots.txt, canonicals, redirects), SEO on-page (títulos, meta descriptions, Open Graph verificado como o crawler `facebookexternalhit` o enxerga), Core Web Vitals, dados estruturados (schema.org/JSON-LD) e busca por IA (AEO/GEO) tratada como SEO comum, conforme o guia de otimização para IA do Google — elegibilidade para snippet, conteúdo pensado nas pessoas, HTML semântico, o relatório de performance de IA generativa — sem práticas que o Google considera desnecessárias para a Pesquisa, como `llms.txt` ou chunking. Gate obrigatório para sites públicos, landing pages, e-commerce e blogs; consultivo nos demais casos. Condicional — spawned por `/devteam:frontend` e `/devteam:fullstack` quando o projeto casa com um Detection Signal, ou diretamente via `/devteam:seo`. Antes de o site existir, ele escreve o guia de SEO (`/devteam:seo-guide`): um documento de planejamento a partir do briefing do cliente, com termos de busca como hipóteses e sem veredito de gate.

### `database-specialist`
Responsável por schema design, otimização de queries, estratégia de índices e seleção de banco de dados. Produz arquivos de migration e planos de migração zero-downtime. Condicional — spawned quando a tarefa toca modelos de dados ou infraestrutura de banco.

### `devops-specialist`
Configura Docker (dev e prod), pipelines de CI/CD (GitHub Actions, GitLab CI, Bitbucket, Jenkins), deployments em VPS e infraestrutura em nuvem (AWS, GCP, Azure, Cloudflare). Condicional — spawned quando a tarefa envolve infraestrutura ou deploy.

### `backend-test-specialist`
Escreve e mantém cobertura de testes backend: testes unitários, de integração, de contrato. Executa após o `backend-developer` completar a implementação. Aplica skills de estratégia de testes e pirâmide de testes.

### `frontend-test-specialist`
Escreve e mantém cobertura de testes frontend: testes de componentes, regressão visual, snapshot testing. Executa após o `frontend-developer` completar a implementação.

### `code-reviewer`
Ponto de entrada de roteamento para `/devteam:review`. Lê o diff, classifica o escopo da mudança e delega para `backend-reviewer`, `frontend-reviewer` ou ambos. Sintetiza os resultados em um único veredicto de review. Em uma PR/MR com violações de regras, rascunha um comentário mencionando os responsáveis; sem nenhum apontamento bloqueante, aprova a PR. Nada é publicado sem confirmação.

### `backend-reviewer`
Review profundo de backend: correção de contratos de API, limites de transação, detecção de N+1, autenticação e autorização, segurança de background jobs, princípios SOLID.

### `frontend-reviewer`
Review profundo de frontend: design de componentes, re-renders desnecessários, acessibilidade (a11y), impacto no tamanho do bundle, correção do gerenciamento de estado, superfície de XSS.

### `security-specialist`
Auditoria focada em segurança: OWASP Top 10, conformidade com LGPD/GDPR, scanning de CVEs de dependências, gerenciamento de secrets, risco na cadeia de suprimentos. Executa no quality gate e também como auditoria standalone (`/devteam:security`).

### `qa-specialist`
Valida o comportamento de features contra critérios de aceitação. Identifica risco de regressão, casos de borda ausentes e gaps comportamentais. Não escreve código — produz um relatório de validação comportamental.

### `technical-writer`
Produz documentação de API, READMEs, runbooks, changelogs e release notes. Roda no tier `repetitive` — escrita estruturada, de baixa ambiguidade e alto volume.

### `setup-assistant`
Conduz o fluxo completo de setup e refresh do projeto. Escaneia arquivos existentes, pergunta sobre o tipo de projeto, coleta configuração e gera documentos de contexto vivos em `docs/`. Rodar novamente em um projeto existente ativa o modo refresh — lê o histórico git desde a última execução e aplica patches apenas nos docs afetados.

---

## Skills de Design

Duas skills de design são empacotadas e vinculadas automaticamente pelo instalador:

| Skill | Caminho | Propósito |
|-------|---------|-----------|
| `frontend-design` | `skills/design/frontend-design/` | Padrões de componentes, técnicas de layout, orientações de design visual |
| `web-design-guidelines` | `skills/design/web-design-guidelines/` | Audita código de UI contra as Web Interface Guidelines da Vercel |

Ambas são necessárias para `frontend-developer` e `ui-ux-designer` trabalharem em tarefas de UI. Nenhuma configuração adicional é necessária — o instalador as vincula automaticamente.
