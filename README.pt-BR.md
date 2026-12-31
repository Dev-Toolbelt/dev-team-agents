# Dev Team Agents

🇺🇸 [See the English Version](README.md)

**Multi-agent development harness** — um harness para organizar agentes de IA no desenvolvimento de software. Agnóstico a tecnologia, ciente do contexto do projeto e mantido colaborativamente.

---

## O que é isso

Não é apenas um pacote de agentes; é a camada que controla como esses agentes planejam, executam, testam, revisam e registram o trabalho.

Cada agente tem um papel definido, expertise e integração com workflows. O que faz disso um harness, e não uma coleção, é tudo o que existe em volta deles — o plan gate que barra execução silenciosa, os hooks de ciclo de vida que garantem memória entre sessões, o roteamento de review, os validadores que mantêm a árvore inteira honesta. Eles coexistem com as regras do seu projeto — as convenções do projeto sempre prevalecem.

18 agentes cobrem todo o ciclo de desenvolvimento: discovery, design, implementação, quality gates e documentação. → Veja a [Referência de Agentes](docs/agents.pt-BR.md) completa.

---

## Começo rápido — Primeiro resultado em menos de 10 minutos

### App desktop (macOS / Windows)

1. Baixe o app na [página de releases](https://github.com/Dev-Toolbelt/dev-team-agents/releases) e abra — ele instala a linha de comando para você
2. Faça login
3. O app verifica git, Python e seu provedor de IA (Claude Code, Codex ou opencode), e oferece corrigir o que for possível
4. Escolha a pasta do projeto, confirme o que foi detectado e inicie a primeira tarefa

A primeira tarefa só lê o código: auditar um módulo ou revisar suas últimas mudanças, no modo somente leitura do provedor.

Nas configurações de um projeto, as integrações abrem a partir de cartões em uma grade. A aba Git pode limpar branches já mescladas e worktrees paradas, mas primeiro mostra uma prévia do que será apagado e não remove nada até você confirmar. A aba Docker mostra quais arquivos compose o projeto usa e permite trocá-los; um mapeamento, por exemplo para arquivos em `infra/`, tem precedência sobre um arquivo compose na raiz do projeto. Enquanto Up ou Down roda, a saída do Compose aparece abaixo da stack.

**New project > Static site** começa um site de cliente a partir de uma única tela: escolha a pasta, o repositório no GitHub, os arquivos de briefing do cliente, as referências de logomarca e se o site usa NuviCMS. O app prepara o projeto, configura o dev-team-agents nele (a seção de roteamento e os blocos de regras no CLAUDE.md / AGENTS.md, para que um health check posterior não encontre nada faltando), cria o repositório e roda o briefing, o guia de SEO, o mapa de conteúdo, o kit de logomarca (com o kit de ícones: ícones de aplicativo, favicons e manifesto web), o design system, a imagem de compartilhamento social e três propostas de layout em alta fidelidade, mostrando cada etapa em andamento. Depois para e espera a escolha de direção do cliente; quando você a registra, a execução monta o protótipo dessa direção, com todas as páginas, e o plano de implementação, cuja primeira sprint prepara o projeto Astro (ADR-0086). Cada documento que a execução grava é versionado, também em repositórios públicos e sem parada de revisão, para que as sprints partam do histórico versionado. O briefing do cliente também é versionado: em um repositório público ele fica público. Um novo projeto de site usa o layout de documentos `site` (ADR-0122): material de marca em `brand/`, propostas de layout e protótipo em `design/` e o kit de logomarca em `brand/logo-kit/`. Projetos existentes mantêm suas pastas. Toda máquina que trabalha em um projeto `site` precisa atualizar para a CLI atual e o núcleo instalado, pois uma CLI antiga rejeita o layout.

**Ferramentas** (o botão ao lado de **New project**) roda o Logo Kit, o guia de SEO e o Design system por conta própria, sem criar um projeto novo. Escolha uma ferramenta e um destino: uma pasta nova neste computador, de onde você salva o resultado como `.zip` ou em uma pasta de sua escolha, ou um projeto já vinculado aqui, onde os arquivos são gravados mas não commitados. Antes de uma ferramenta rodar, o app faz as perguntas dela em **Dúvidas da ferramenta**: uma lista numerada, com um campo por pergunta e a recomendação a um clique em **Usar a recomendação**. Ele verifica de novo com as suas respostas, até três rodadas, e depois roda com elas. Uma verificação que falha oferece **Verificar de novo**; na terceira rodada, **Executar assim mesmo** roda com as recomendações. **Baixar log** salva o log de uma execução ou de uma verificação em um arquivo de texto, com as pastas pessoais e os segredos ocultados; ele ainda pode conter dados de clientes. A verificação não grava nada em um projeto.

**Execuções** (Runs) continuam em segundo plano. Uma execução de ferramenta ou de site estático pode ser minimizada com **Minimizar** e segue rodando, e várias execuções podem rodar ao mesmo tempo, inclusive duas da mesma ferramenta; um nome repetido recebe o sufixo " (2)". O segmento **Execuções** da barra de status (`Cmd+J` no macOS, `Ctrl+J` nos demais) abre um painel no canto inferior direito com as execuções ativas. A seção **Execuções**, no rodapé da barra lateral, também as lista. Uma execução para um projeto já ocupado entra na fila desse projeto e começa sozinha quando o projeto fica livre; a fila é esvaziada ao fechar o app. A seção **Execuções** lista as execuções em andamento e o histórico de todas as execuções deste computador, inclusive as iniciadas pela CLI, marcadas como "via CLI". A seção **Biblioteca** de um projeto, no grupo **Project** da barra lateral, está sempre listada. Ela mostra os arquivos que as execuções de ferramentas e de site estático produziram.

### Atualizações integradas

O app desktop coordena as atualizações do aplicativo, da CLI e do núcleo compartilhado. Em
**Configurações**, ative explicitamente as atualizações automáticas neste computador; essa opção é
separada da preferência de projeto `auto_update`. As verificações são somente leitura até você
escolher **Atualizar agora** (ou ativar a opção), e o app mostra o progresso medido do download antes
de reiniciar automaticamente.

Os canais gerenciados são Homebrew, a instalação padrão por usuário em `~/.local` no macOS e o
instalador Windows x64 por usuário. Um caminho personalizado da CLI nunca é substituído
automaticamente. A ordem é CLI, depois `devteam update` para o núcleo compartilhado (incluindo a
sincronização dos providers não fixados; pins permanecem), e por fim a entrega do App preparado. O
comando `devteam update` existente atualiza o store do núcleo; ele não substitui o executável da CLI.

As atualizações automáticas exigem uma release assinada. O App precisa carregar a chave pública
Ed25519 de confiança injetada no build; o manifesto e o payload da CLI precisam ser verificados; os
artefatos macOS precisam de assinatura Developer ID e notarização; e os instaladores Windows precisam
do emissor Authenticode configurado. Builds de desenvolvimento, sem assinatura ou sem chave falham
com segurança e pedem uma release manual. Este repositório não afirma ter executado uma release
assinada de produção até que essas credenciais e artefatos de CI existam.

As atualizações usam o modal reutilizável `AppDialog` dentro do App, com seu logo, suas cores e
sua aparência. Os demais diálogos adotarão esse componente compartilhado gradualmente.
Verificações em segundo plano não exibem avisos quando somente restrições de desenvolvimento,
assinatura ou configuração de confiança impedem a atualização. Uma verificação explícita explica
essas restrições no modal; os códigos ficam nos detalhes técnicos expansíveis. Fechar o modal
mantém a atualização em andamento, e falhas reais continuam visíveis.

### Idioma do app

Abra **Configurações** no menu de navegação, ao lado de Catálogo e Skills globais. A tela não precisa de projeto. O grupo **App** traz o **Idioma do app**, que é salvo assim que você escolhe:

- **Automático** (padrão): segue o idioma do sistema operacional. Em um computador configurado em português, o app usa Português (Brasil); em qualquer outro idioma, usa English.
- **English**
- **Português (Brasil)**

A configuração vale para a conta de usuário do sistema operacional deste computador. Ela cobre todas as telas, os menus nativos, a bandeja, a janela Sobre, as caixas de diálogo do app e as notificações do sistema que o app consegue traduzir. Um texto sem tradução aparece em inglês. O conteúdo fornecido pela linha de comando, como entradas do catálogo, mensagens, erros e dicas da CLI, é mostrado como foi recebido. O mesmo vale para as notificações que o app não consegue traduzir, que podem aparecer no idioma dos agentes.

O Idioma do app é separado do **Idioma da conversa**, a preferência `language`, que define o idioma em que os agentes respondem a você. Alterar um não altera o outro.

Datas e números seguem o formato regional do sistema operacional. Valores em dinheiro são sempre exibidos em dólares americanos (US$).

### Auto Pilot

Abra **Configurações** antes de iniciar uma execução longa do Auto Pilot. A seção **Auto Pilot** tem o controle temporário **Manter este computador acordado**. Ele usa uma solicitação em memória do app desktop e começa desligado a cada reinício do app. Continua ativo quando uma janela fica oculta na bandeja e é liberado quando você desliga o controle ou encerra o app.

O controle não altera os planos de energia do macOS ou do Windows e não executa `pmset`, `powercfg`, `sudo` nem comandos como administrador. Mantenha o computador conectado à energia. Fechar a tampa do notebook, hibernação forçada, desligamento, reinício ou bateria crítica ainda podem interromper a execução. O app desktop precisa permanecer aberto.

As abas dos provedores mostram a preparação necessária e copiam somente o comando abaixo. Copiar não inicia um provedor nem uma execução do Auto Pilot.

| Provedor | Comando | Antes de sair |
|---|---|---|
| OpenAI Codex | `$devteam-autopilot start` | Em `/hooks`, revise e habilite somente os hooks do devteam. Defina `approval_policy = "never"` e limite o sandbox à worktree e aos comandos aprovados. |
| Claude Code | `/devteam:autopilot start` | Use o modo de permissão `acceptEdits` ou `auto` e permita somente os comandos exigidos pelo plano aprovado. |
| OpenCode | `/devteam:autopilot start` | Permita edições e os comandos do plano aprovado usando a sintaxe de permissões da versão instalada. O plugin do dev-team precisa conseguir refazer o prompt de um turno parado. |

O app nunca grava a configuração dos provedores, altera permissões deles nem inicia a execução por você. Use `Run attended` quando a preparação do provedor ainda não estiver pronta.

No Codex Desktop, use esta nova tentativa apenas ao iniciar um plano aprovado com
commits locais. Se a escolha chegar separadamente ou o início retornar `not_armed`,
envie `$devteam-autopilot start` em uma nova mensagem na mesma conversa.
Se o erro incluir `details.unrouted`, siga primeiro a orientação de `devteam sync`.
Para uma execução pausada, use `$devteam-autopilot resume`.
Aguarde o identificador da execução antes de sair. Se ele não aparecer,
confira a confiança dos hooks em `/hooks`.

### Só a linha de comando

```bash
brew install dev-toolbelt/devteam/devteam    # macOS, quando o primeiro release for publicado
winget install DevToolbelt.Devteam           # Windows, quando o primeiro release for publicado
bash scripts/install-cli.sh --from .         # hoje: a partir de um clone
devteam start                                # dentro do seu projeto
```

Comece com cinco comandos — `plan`, `fix`, `review`, `commit`, `pr`. Os outros aparecem conforme você usa.

## Pré-requisitos

**Python 3** precisa estar instalado no sistema — ele alimenta o motor de renderização e os merges seguros de JSON no `settings.json`. Nada além do seu CLI de escolha é necessário.

Se estiver ausente, o instalador, o atualizador e o `/devteam:health-check` vão avisar e continuar em modo degradado. Instale com:

| Sistema | Comando |
|---------|---------|
| macOS | `brew install python3` |
| Linux (Debian/Ubuntu) | `sudo apt install python3` |
| Linux (Fedora/RHEL) | `sudo dnf install python3` |
| Windows | [python.org/downloads](https://www.python.org/downloads/) ou `winget install Python.Python.3` — no Git Bash, `python3`, `python` ou o launcher `py` funcionam: os scripts usam o que for Python 3.9+ (o stub da Microsoft Store é ignorado) |

### Ferramentas auxiliares, instaladas para você

O instalador do CLI e todo `devteam bind` instalam as ferramentas de que os agentes dependem, sem perguntar, e listam cada uma conforme instalam: `rg`, `fd`, `jq`, `ast-grep`, `tokei`, `delta` (busca e revisão de diff com menos tokens), `codegraph` (grafo do código servido aos agentes via MCP), `gitleaks` (varredura de segredos) e `semgrep` (análise estática de segurança). Cada download tem versão fixada e é conferido pelo sha256, nada precisa de `sudo`, e uma ferramenta que não pode ser instalada é reportada e pulada sem interromper a instalação. `devteam tools list` mostra o que você tem, `devteam tools install` tenta de novo e `DEVTEAM_SKIP_TOOLS=1` desliga a instalação (imagens de CI, máquinas gerenciadas). O semgrep precisa de Python 3.10+ e não tem build nativo para Windows.

Com o `gitleaks` instalado, um `git commit` feito por um agente é varrido antes e recusado quando carrega algo que parece um segredo. Um falso positivo é marcado com um comentário `gitleaks:allow` na linha ou com o fingerprint dele no `.gitleaksignore`.

---

## Instalação rápida

| CLI | Comando único | Docs |
|-----|---------------|------|
| **Claude Code** | `curl -sSL https://raw.githubusercontent.com/Dev-Toolbelt/dev-team-agents/main/scripts/install.sh \| bash` | [docs/install-claude.md](docs/install-claude.md) |
| **opencode** | `bash <(curl -sSL .../scripts/install-provider.sh) opencode` | [docs/install-opencode.md](docs/install-opencode.md) |
| **Codex CLI** | `bash <(curl -sSL .../scripts/install-provider.sh) codex` | [docs/install-codex.md](docs/install-codex.md) |

Execute o comando a partir da **raiz do seu projeto**. O instalador Claude pergunta o idioma preferido. opencode e Codex CLI **não são empacotados** no slim install do Claude — eles são inicializados sob demanda via `install-provider.sh`.

O opencode precisa ser a versão **1.18.29 ou posterior** na linha 1.x, ou **2.3.0 ou posterior** na linha 2.x. O plugin roda nas duas. Veja [versões suportadas do opencode](docs/providers.md#opencode-versions).

> Mapa tier → modelo completo, limitações conhecidas e como adicionar um novo provider: [docs/providers.md](docs/providers.md)

Cada tier agora tem uma lista ordenada de prioridade de modelos, resolvida para o primeiro modelo que o provider indica como disponível nesta máquina (com fallback para a entrada primária quando nada corresponde).

Após instalar o Claude, inicie o fluxo de setup:

```
Ajude-me a configurar este projeto com dev-team-agents
```

> **Opções avançadas do Claude** — versão específica, atualização, pin de versão, auto-update, notificações e layout de diretórios: [docs/installation.pt-BR.md](docs/installation.pt-BR.md)

---

## Entrando na conta

Uma conta com dev-team-agents é necessária para usar o framework ([ADR-0029](docs/development/adrs/0029-mandatory-accounts-owned-by-the-cli-licensed-through-a-signed-offline-entitlement.md)).

**Nesta versão**, a exigência da conta é anunciada mas não é obrigatória — você pode rodar sem entrar na conta, embora um banner vá lembrá-lo. **A próxima versão minor vai impor a exigência** e bloqueará comandos gated até que você entre.

### Entre uma vez por máquina

Após a instalação, entre com:

```bash
devteam auth login
```

Você será perguntado qual método quer usar para entrar:

| Método | Como funciona |
|--------|---------------|
| Email (sem senha) | Receba um código de 8 dígitos por email, digite-o para entrar. Nenhuma senha para lembrar. |
| Email + senha | Crie uma conta com email e senha (10–64 caracteres). |
| Google OAuth | Entre com sua conta Google; abre seu navegador de sistema. |
| GitHub OAuth | Entre com sua conta GitHub; abre seu navegador de sistema. |

O token de atualização é armazenado na sua máquina: no Keychain no macOS, com DPAPI no Windows e, no Linux, em um arquivo 0600, que `devteam auth status` informa como inseguro porque lá não há keychain do SO. Você pode revogá-lo a qualquer momento com `devteam auth logout`.

### O que funciona offline

Depois de entrar, dev-team-agents funciona **offline por até 7 dias**. Depois disso, uma verificação online é necessária para atualizar sua licença e continuar. Isso garante que você tenha tempo para trabalhar ininterruptamente mesmo se estiver longe da rede.

### Saiba mais

- **Política de Privacidade**: [PRIVACY.md](PRIVACY.md) — que dados coletamos e como os protegemos
- **Termos de Uso**: [TERMS.md](TERMS.md) — exigências de conta, trial e licenciamento

---

## Instalação global (prévia da v3)

O `devteam` instala o framework **uma vez por máquina** e vincula cada projeto a ela, então uma atualização é aplicada uma vez em vez de uma vez por projeto. O marco M1 — store, bind, pin de versão e migração do v2 — já funciona. O CLI é instalado junto com suas dependências ([ADR-0028](docs/development/adrs/0028-the-devteam-cli-installs-with-its-dependencies-on-windows-and-macos.md)), a partir da primeira release que o contém:

| Plataforma | Instalar o CLI | Dependências |
|------------|----------------|--------------|
| macOS / Linux | `curl -fsSL https://raw.githubusercontent.com/Dev-Toolbelt/dev-team-agents/main/scripts/install-cli.sh \| bash` — ou `bash scripts/install-cli.sh --from .` num clone | Python 3.9+ e git; no macOS o script abre o instalador das Command Line Tools quando faltam |
| Windows | `devteam-setup-<versão>-<arch>.exe` das [releases](https://github.com/Dev-Toolbelt/dev-team-agents/releases), ou **Install the CLI** no app desktop | Nenhuma: o instalador traz o próprio Python e oferece instalar o Git for Windows |

Os dois instalam só para o seu usuário, colocam o `devteam` no PATH e instalam o framework no store. Quando o framework que o instalador traz é mais novo que o ativo, o instalador o torna ativo e roda `devteam sync --all`. Ele nunca volta o framework ativo para uma versão mais antiga. O tap do Homebrew e o pacote winget ainda serão publicados.

| Passo | Comando |
|-------|---------|
| Vincular um projeto | `devteam bind /caminho/do/projeto` |
| Listar o que está disponível | `devteam catalog agents|skills|commands` |
| Gerenciar suas skills globais do Claude / Codex / opencode | `devteam skills list\|show\|install\|remove` |
| Conectar contas do GitHub, Jira e Cloudflare | `devteam integration connect github\|jira\|cloudflare`, test, disconnect, config |
| Ver as tarefas dos agentes em todos os projetos vinculados (o Quadro do app lê o mesmo) | `devteam tasks list\|watch` |
| Ver a árvore de agentes de uma sessão, com duração, modelo, tokens, custo estimado pela tabela pública, trechos limitados de prompts e detalhes de review disponíveis | `devteam tasks trace <session>` |
| Pesquisar as sessões, turnos e a árvore de agentes de um projeto como um único grafo, incluindo tokens, custo estimado pela tabela pública e disposições explícitas de review quando registradas (o Canvas do app lê o mesmo) | `devteam tasks graph --project <id>` |
| Ver quais tarefas da sprint estão prontas, bloqueadas ou com claim, e as ondas que as dependências implicam | `devteam backlog ready` |
| Verificar o grafo de dependências de um arquivo de sprint (ciclos, ids desconhecidos, ondas fora de ordem) | `devteam backlog lint` |
| Consultar dependências e conflitos de execução entre sprints, incluindo pré-requisitos externos | `devteam backlog graph [<escopo>] --json` |
| Mostrar as telas, estados, links de protótipo fixados e lacunas de design em aberto de uma tarefa de sprint (layout gated) | `devteam design slice TASK-NNN` |
| Ver custo e confiabilidade por agente e comando, ou os agregados do dashboard de um projeto; combine `--trend-from AAAA-MM-DD` e `--trend-to AAAA-MM-DD` para um período inclusivo em UTC no gráfico | `devteam insights report` · `devteam insights report --project <id>` |
| Ler como o ambiente local deste checkout sobe e para (o catálogo em `project.json`), mostrar os comandos que rodaria e o motivo de perguntar, e pedir ou esquecer aprovações lembradas | `devteam environment show` · `devteam environment record` · `devteam environment request` · `devteam environment forget` |
| Ver quais stacks Docker pertencem a cada checkout, subir ou derrubar uma stack (inclusive de worktree), parar as stacks deste checkout e remover stacks órfãs de worktree (prévia primeiro), além de remover os volumes de uma stack isolada de worktree | `devteam docker status` · `devteam docker up` (prévia; adicione `--apply` para subir, e `--stream` para ver a saída do Compose enquanto roda) · `devteam docker down` (`--stream` também; `--if-idle` recusa uma stack em uso; `--volumes --expect <digest>` com o digest de `devteam docker status --volumes`) · `devteam docker stop` · `devteam docker clean --orphans` (prévia; adicione `--apply` para remover; `/devteam:down orphans` roda a mesma prévia) |
| Listar os processos locais que sobraram em worktrees e parar os escolhidos (só SIGTERM; não verificado no Windows) | `devteam process list` · `devteam process stop --process <pid>:<id>` |
| Listar as pastas temporárias que as sessões deixaram e limpar as escolhidas (só sessões do Claude Code; não verificado no Windows) | `devteam temp list` · `devteam temp clean --apply --folder <id>:<path>` |
| Ler worktrees, branches, pull requests, alterações em stage e sem stage e o log de commits de um checkout (somente leitura) | `devteam git worktrees` · `devteam git status` · `devteam git branches` · `devteam git log` · `devteam git prs` (cada um aceita `--path`; adicione `--json` para o contrato do app) |
| Iniciar, retomar, parar e revisar uma execução do autopilot, e ler seu relatório da manhã e o log de decisões (`--json` para o contrato do app) | `devteam autopilot` (`start`, `resume`, `status`, `report`, `list`, `show`, `resolve`; os demais são do agente e dos hooks) |
| Consultar uma orquestração de sprints por dependências e suas evidências de fork, execução, revisão e integração | `devteam sprint-run status <id> --json` |
| Criar um projeto de site de cliente e rodar suas etapas sem supervisão: repositório, briefing, guia de SEO, mapa de conteúdo, kit de logomarca, design system, imagem de compartilhamento social, layouts, aprovação do cliente, protótipo, plano de implementação (o **New project** do app faz o mesmo) | `devteam workflow run static-site [--option cms=nuvicms]`, depois `devteam workflow answer approval --choice <id>` e `run --resume` (`list`, `preflight`, `status`, `artifact`, `export`) |
| Comparar o diff da branch com os ADRs e regras de reuso da base antes de um PR (`--base <ref>`, `--json`) | `devteam check` |
| Listar regras candidatas a partir de correções antigas e threads de review resolvidas em PRs (nada é escrito) | `devteam mine sessions` · `devteam mine reviews` |
| Fazer as perguntas pré-execução de uma ferramenta sem rodá-la (a verificação não grava nada em um projeto) e depois rodá-la com as respostas de um arquivo | `devteam workflow clarify <ferramenta> --standalone --provider p` · `devteam workflow run <ferramenta> --standalone --provider p --answers-file <json>` |
| Atualizar todos os projetos de uma vez (depois remove as versões do core que nada usa, mantendo a anterior para rollback; `--no-gc` mantém todas). Um projeto com um workflow em execução é pulado e reportado | `devteam update` |
| Manter um projeto numa versão | `devteam pin 3.0.0` |
| Converter uma instalação v2 existente, em qualquer formato (o `bind` recusa; o diálogo de bind do app oferece) | `devteam migrate --apply --untrack`, depois o commit |
| Mover a memória de um projeto para o store | `devteam upgrade --apply` |
| Gerenciar credenciais (definir, obter, auditar, migrar v2) | `devteam cred set\|get\|list\|unset\|import\|check\|backends` |

Rodando de um clone no Windows, chame o CLI como `py -3 scripts\cli\devteam …` — o shebang do arquivo sem extensão não executa lá. Um projeto vinculado guarda um `.dev-team-agents/project.json` commitado (sua identidade e suas pastas de conhecimento) e dois links para o store (`scripts/`, `templates/`); nenhuma cópia do framework, e nenhum diff de framework no repositório do seu produto.

`devteam bind` usa `--mode=auto` por padrão, que resolve para **`link`** (symlinks para o store, ou junctions NTFS no Windows sem o Modo de Desenvolvedor) em qualquer sistema de arquivos que suporte um dos dois — o modo recomendado, já que um `devteam update` posterior chega a todo projeto vinculado assim sem nenhum passo extra. `copy` (o fallback para um sistema de arquivos sem symlinks e sem junctions) e o modo opcional `vendored` também recebem cada atualização: o `devteam update` roda o sync de todo projeto vinculado, e um projeto fixado (pin) continua na versão fixada. Rode `devteam sync` em um projeto específico, à mão, só quando o update pulou esse projeto ou o sync dele falhou; o `devteam update` informa os dois casos. Quando um sandbox do Codex no Windows não conseguir ler o core do devteam pelo link, rode `devteam store access --repair`; escolha `copy` se isso não resolver (ADR-0137). Se um link sumir — um `git rebase` para um commit que ainda tinha `.dev-team-agents/scripts` vendorizado o remove — o próximo hook refaz o bind do projeto sozinho através do pointer `.dev-team-agents/core-dir`, no Claude Code, no Codex e no opencode.

Caminhos de skills como `.dev-team-agents/skills/<categoria>/<nome>/SKILL.md` só resolvem em um projeto vinculado depois que ele roda `devteam sync` uma vez nesta versão. Um projeto vinculado antes disso não tem uma pasta de skills em `.dev-team-agents/` até esse sync. `devteam doctor` avisa sobre qualquer caminho de skill que ainda não resolve.

Um bind em `link` para o Claude Code também dá ao Claude acesso de leitura ao diretório `core/versions` do store, onde ficam as skills linkadas, junto com uma regra deny de `Edit` no mesmo diretório. As duas entram no `.claude/settings.local.json` do projeto; suas próprias entradas são mantidas, o `devteam unbind` remove o que o bind adicionou, e nada é concedido se a regra deny não puder ser escrita ou se o git rastreia esse arquivo. opencode e Codex não recebem essa entrada. **A regra deny não é um sandbox.** Ela bloqueia as ferramentas de arquivo do Claude e as escritas via shell que o Claude Code reconhece, mas um comando de interpretador que você permitir, como `python3 -c "open(path, 'w')"`, ainda consegue escrever nesse diretório, que todo projeto vinculado em `link` carrega.

Clientes que ainda não suportam os schemas do store podem usar `devteam backlog status` (somente leitura) e
`devteam sprint-run manifest --base <branch>` (grava apenas o consentimento local da máquina; não autoriza execução).

> Layout do store, modos de bind, registro de hooks, contrato `--json` e códigos de saída: [CLAUDE-md/cli.md](CLAUDE-md/cli.md)

### Integrações — GitHub, Jira e Cloudflare

Conecte suas contas GitHub, Jira e Cloudflare uma vez; cada projeto na sua máquina pode usá-las. Tokens são armazenados de forma segura no keychain do SO e nunca são exibidos novamente. Vinculações específicas por projeto (qual repositório, qual projeto Jira, qual zona do Cloudflare) são commitadas em cada projeto para que seu time fique sincronizado.

**Crie tokens:**
- **GitHub**: [Tokens de acesso pessoal (fine-grained)](https://github.com/settings/personal-access-tokens/new) — selecione **Repository access: Public repositories (read-only)** e permissões **Metadata (read-only)**, ou para repositórios privados conceda **Contents (read-only)** + **Metadata (read-only)**.
- **Jira Cloud**: Tokens de API em [id.atlassian.com](https://id.atlassian.com/manage-profile/security/api-tokens). Você também precisará do seu email. Para Jira Data Center auto-hospedado, use um Personal Access Token (PAT).
- **Cloudflare**: um [API token](https://dash.cloudflare.com/profile/api-tokens) com escopo restrito às permissões de que seus agentes precisam (ex.: **Zone: DNS: Edit**, **Zone: Cache Purge: Purge**). Nunca a Global API Key.

Conecte com:
```bash
devteam integration connect github
devteam integration connect jira --field site_url=https://acme.atlassian.net --field email=me@example.com
devteam integration connect cloudflare --field account_id=<account-id>
```

Cada prompt lê o token apenas da entrada padrão — nunca da linha de comando, o que o deixaria no histórico do shell. O token é enviado apenas à origem configurada via HTTPS e armazenado no keychain da sua máquina.

Depois, em cada projeto, vincule a integração ao seu repositório ou projeto:
```bash
devteam integration prepare github repository owner/repo-name --path /caminho/do/projeto
devteam integration config set jira project_key PROJ
devteam integration config set cloudflare zone_id <zone-id>
```

`integration prepare` exige acesso de leitura a um repositório GitHub existente. Ele inicializa ou prepara o Git local, restaura as exclusões do bind após uma inicialização tardia, busca todas as branches remotas e faz checkout, tracking ou fast-forward seguro quando os históricos são compatíveis. É seguro repetir a operação e preserva arquivos locais que não entram em conflito. Ele nunca cria um repositório no GitHub, faz commit, push, cria um commit de merge, faz rebase ou substitui uma origem existente. Se um conflito for encontrado depois da inicialização ou do fetch, essa preparação segura pode permanecer para a próxima tentativa, mas os arquivos locais não são sobrescritos. A autenticação de repositórios privados é usada somente pelo processo de fetch.

No app desktop, abra **Projeto → Integrações → GitHub** e escolha **Salvar** na primeira configuração ou **Sincronizar repositório** para tentar novamente. Você também pode usar `devteam integration resources github repos`, `devteam integration resources jira projects` e `devteam integration resources cloudflare zones`.

**Agentes podem executar chamadas à API do Cloudflare** (registros DNS, purge de cache, regras de WAF e cache, rollback do Pages, inspeção de Workers/R2/KV/D1) com `devteam integration call cloudflare <MÉTODO> <endpoint>` ([ADR-0031](docs/development/adrs/0031-agents-call-integration-apis-through-a-cli-proxy-that-holds-the-token.md)). A CLI faz a requisição com o token armazenado, então o token nunca chega ao agente, ao chat ou ao ambiente. Leituras rodam livremente; toda escrita (`POST`/`PUT`/`PATCH`/`DELETE`) exige `--allow-write`, que os agentes só passam depois que você confirma a alteração exata. Além disso, o `devteam bind` grava a regra de aprovação nativa de cada provider ([ADR-0032](docs/development/adrs/0032-bind-writes-provider-native-ask-rules-for-integration-writes.md)), então Claude Code, opencode e Codex pedem a sua aprovação antes de qualquer escrita — um prompt que o agente não consegue responder por você (o Codex aplica a regra quando você marca o projeto como confiável; o `devteam doctor` avisa). Endpoints cuja resposta é uma credencial são recusados sempre, e toda chamada fica registrada no log de auditoria de credenciais.

O app desktop também tem uma aba **Credentials** (Credenciais) em cada tela de projeto para criar e editar `.dev-team-agents/credentials.local.json` como uma árvore livre, com segredos por campo, flag de produção por grupo, busca, duplicação de grupos e ordenação por arrastar e soltar — ou use `devteam cred local init`, `show` e `patch` da CLI. Um segredo digitado ali vai para o cofre de segredos da máquina (Keychain, DPAPI) e o arquivo guarda só uma referência; `devteam cred local secure --apply` tira do arquivo os segredos que ainda estão em texto puro.

**Trackers de backlog** (sprints, épicos e tarefas em GitHub Issues, e o protocolo para outras ferramentas): [docs/tracker-protocol.pt-BR.md](docs/tracker-protocol.pt-BR.md).

---

## Primeiros Passos

Após instalar, inicie o fluxo de setup dizendo ao seu CLI:

```
"Ajude-me a configurar este projeto com dev-team-agents"
```

O `setup-assistant` irá:

1. **Detectar** se é um setup inicial ou um refresh de configuração existente — e adaptar o comportamento
2. **Escanear** arquivos existentes (README, CLAUDE.md, manifestos de pacotes, histórico git) e resumir o que encontrou
3. **Perguntar** qual tipo de projeto é este: novo do zero, herdado/inacabado, ou manutenção de sistema em produção
4. **Coletar** configuração em uma única troca: testes necessários, plataforma de CI/CD, provedor de nuvem, issue tracker
5. **Apresentar um plano** para sua aprovação antes de criar ou modificar qualquer coisa
6. **Gerar** documentos de contexto vivos em `docs/` (stack, arquitetura, padrões de código, índice de backlog) e acrescentar uma seção compacta de roteamento `## dev-team-agents` (menos de 50 linhas, carregada a cada turno) ao `CLAUDE.md` e, quando Codex ou opencode está instalado, ao `AGENTS.md` — o mesmo texto nos dois
7. **Confirmar** o que foi configurado e indicar o guia de workflow relevante

O setup completo tipicamente leva de 5 a 10 minutos. Rodar novamente em um projeto existente ativa o modo refresh — lê o histórico git desde a última execução e aplica patches apenas nos docs afetados.

---

## Métricas de Uso

Curioso sobre como os agentes e comandos são usados na prática? Veja o relatório mais recente de uso anônimo: [docs/reports/metrics-last-20-days.md](docs/reports/metrics-last-20-days.md).

---

## Slash Commands

Após a instalação, Claude Code e opencode expõem slash commands sob o namespace `/devteam:`. No Codex, o padrão local ao projeto é o caminho por skill `$devteam-<name>`. Cada entrypoint dispara os agentes corretos e limita automaticamente sua atuação à branch ou worktree atual do git. O trabalho concluído fecha em um único formato: um título marcado com ✅, ⚠️ ou ❌, depois apenas as seções que ele precisa (veja [mensagem de encerramento](skills/shared/output-format/references/closing-message.md)).

Os comandos de implementação também recebem uma tarefa de sprint (`/devteam:backend TASK-003`): leem a spec dela e os cenários que ela cobre, escrevem primeiro os testes que falham a partir desses cenários quando o projeto exige testes, implementam só o que eles cobrem e marcam a tarefa como concluída depois do review. As specs são verificadas ao fim de cada sessão quanto a IDs, dependências e links de tarefa quebrados ([ADR-0037](docs/development/adrs/0037-spec-status-scenario-ids-and-a-mechanical-spec-lint-close-the-spec-driven-loop.md)).

**Sistemas novos ganham um fluxo de documentação com gates** ([ADR-0045](docs/development/adrs/0045-a-gated-pre-implementation-documentation-flow-is-the-default-docs-layout-for-new-projects.md)). `/devteam:setup` em um projeto novo grava `"docs_layout": "gated"` no `project.json` (um projeto de site grava `"site"`, e o setup mantém o layout já gravado; ADR-0122) e cria o layout a partir de `docs/process.md`: entradas brutas datadas em `docs/source/`, `prd.md`, `glossary.md` e `nfr.md`, os docs técnicos (índice `trd.md`, `data-model.md`, `api-contracts.md`, `security/threat-model.md`, `adr/`) e, em projetos com UI, `design/tokens.json`, flows e screenshots por estado. O `/devteam:plan` então percorre os estágios em ordem — entradas brutas, produto, técnico e design em paralelo após a aprovação do PRD, reconciliação, spec da feature, plano — e para em cada gate para a sua aprovação. Cada fato tem um único documento dono, então o schema fica só em `data-model.md` e os endpoints só em `api-contracts.md`. Arquivos em `docs/source/` e `docs/design/prototypes/` nunca são editados, e um hook garante isso em todos os provedores. Uma tarefa cujo contrato tem ponto em aberto, ou uma tarefa de frontend sem screenshots aprovados, é reportada como Not Ready e recusada. Projetos que já usam `docs/development/` continuam funcionando sem mudança; o `/devteam:health-check` oferece uma migração opt-in. O fluxo de cada feature fixa uma versão de protótipo no frontmatter, e uma nova importação devolve os screenshots dessa feature ao estado de rascunho até serem aprovados de novo. `design/screen-map.md` mapeia papéis, navegação, jornadas e lacunas de design entre as features. Uma tarefa de frontend lista as telas que constrói no campo `**Screens**:`, e uma tarefa que toca uma tela com lacuna de design em aberto fica como Not Ready; os agentes leem o design de uma tarefa com `devteam design slice TASK-NNN`, em vez de arquivos de fluxo inteiros e de todos os screenshots ([ADR-0117](docs/development/adrs/0117-gated-design-artifacts-have-one-pinned-prototype-version-per-feature-stable.md)).

| Command | O que faz |
|---------|-----------|
| `/devteam:setup` | Onboarding — detecta primeira execução ou refresh, e então o setup-assistant configura `CLAUDE.md`, `docs/`, a wiki e suas preferências |
| `/devteam:plan` | Planejamento — o product-analyst lidera e produz um documento de requisitos só de negócio por escopo e uma spec por feature; o software-architect entra em pedido técnico explícito ou quando uma spec aciona o gate de contrato. Um pedido de planejamento em linguagem natural segue o mesmo caminho |
| `/devteam:backend` | Implementação backend — backend-developer + database-specialist → backend-test-specialist |
| `/devteam:frontend` | Implementação frontend — frontend-developer + ui-ux-designer → frontend-test-specialist |
| `/devteam:mobile` | Implementação mobile — mobile-developer + ui-ux-designer (quando relevante) |
| `/devteam:fullstack` | Implementação full-stack — times de backend + frontend em paralelo; depois que você aprova o plano, continua em autopilot (`--attended` desativa) |
| `/devteam:sprint` | Executa sprints aprovadas do `/devteam:plan` — por padrão cada sprint na sua própria worktree em `sprint/<scope>-<n>`, com infra isolada quando o projeto usa Docker, as tarefas em ordem; um pedido com várias sprints roda um fork da sessão por sprint (com `sprint_execution_strategy=worktree`, vários números ou caminhos rodam nesta sessão, as independentes (`Runs with`) em paralelo, e `--all` só mostra o comando com `--orchestrate` e a seleção de sprints); worktree por tarefa continua como opção para uma sprint; o agente da tarefa preso à sua spec e consultando seus documentos antes de perguntar, cada tarefa revisada, retomável; o grafo de dependências passa por lint, uma tarefa com bloqueio ainda aberto fica retida, as tarefas recebem claim para que uma segunda sessão na mesma sprint seja avisada em vez de refazer o trabalho, e a sprint ativa é reinjetada após uma compactação; depois que você aprova o plano, continua em autopilot (`--attended` desativa); `/devteam:sprint status` mostra o andamento de todas as sprints, do que cada sprint aberta depende e quais podem rodar em paralelo, no `language` do projeto |
| `/devteam:orchestrate` | Faz a sessão atual rodar como o `orchestrator`: encaminha cada pedido ao fluxo e aos agentes certos, faz a ponte entre eles e você, e confere cada resultado (resultado do spawn, marcador de review) antes de considerá-lo pronto. Ative `orchestrator_default` para torná-lo o padrão da sessão no Claude Code; no opencode escolha-o no seletor de agentes, no Codex rode `$devteam-orchestrate` a cada sessão |
| `/devteam:spec` | Spec retroativa — escreve a spec de uma feature que já existe a partir do código, dos testes e dos docs; o qa-specialist confere cada cenário com a feature rodando, os testes existentes recebem o token do cenário e você decide cada divergência (descrever como está construído, ou manter o comportamento pretendido e corrigi-lo) |
| `/devteam:brief` | Kickoff de cliente, só negócio — briefing estratégico a partir dos arquivos de briefing do cliente, um ou vários (`pdf`, `docx`, `txt`, `md`) (product-analyst) |
| `/devteam:briefing` | Planeja um projeto usando o formulário de briefing preenchido pelo cliente como referência máxima |
| `/devteam:brand` | Identidade visual — guia de marca e design system a partir da logo do cliente (ui-ux-designer) |
| `/devteam:layout` | Três propostas de layout distintas em alta fidelidade a partir de uma pasta de referências (briefing, referências, logomarcas) para aprovação do cliente: HTML, CSS e JS reais da home de cada direção sobre os tokens do design system, exibidos em molduras de desktop e mobile, salvas localmente, ou publicadas como Artifact privado no Claude Code com `--publish` (ui-ux-designer) |
| `/devteam:prototype` | A direção de layout aprovada como protótipo portável de todas as páginas do mapa de conteúdo, com cada texto marcado pelo id do seu campo e notas de port para o projeto Astro (frontend-developer) |
| `/devteam:content-map` | Todas as páginas, seções e campos de um site de cliente, com ids de campo estáveis e onde cada valor vai morar, a partir do briefing e do guia de SEO (product-analyst) |
| `/devteam:site-plan` | Specs e sprints de um site de cliente a partir do mapa de conteúdo e do protótipo aprovado; a primeira sprint prepara o projeto e, com NuviCMS, instala e conecta o SDK dele (software-architect + product-analyst) |
| `/devteam:logo-kit` | Reconstrução fiel da logomarca atual do cliente a partir de uma referência, com acabamento plano: master vetorial, variações de composição e de contraste e uma prancha de cores, gravados na pasta versionada `kit-logomarca/` (`brand/logo-kit/` em um projeto `site`). O kit de ícones em `icones/` traz o símbolo, os ícones de aplicativo, os selos, os favicons, o manifesto web de aplicativo e as tags de cabeçalho do site; exibido como Artifact privado no Claude Code, a menos que `--local` seja passado |
| `/devteam:og-image` | Imagem padrão de compartilhamento social do cliente, dimensionada conforme as regras de preview de compartilhamento, com o título e a linha de CTA do briefing, o master da logomarca e as cores da marca, gravada em `og-image/` ao lado do guia de marca, com SVG editável e `og-tags.html` (as tags Open Graph e Twitter da imagem); sobrescrita a cada execução, mas alterações não commitadas nesse diretório nunca são sobrescritas; exibido como Artifact privado no Claude Code, a menos que `--local` seja passado (ui-ux-designer) |
| `/devteam:design-system` | Um documento de design system autocontido a partir da logo do cliente e, opcionalmente, de um briefing; a partir de um kit de logo ele também lê a prancha de cores do kit e é onde essas cores ficam registradas (ui-ux-designer) |
| `/devteam:design` | Design UI/UX — ui-ux-designer |
| `/devteam:relayout` | Refazer o layout de uma tela existente para corresponder a referências visuais — ui-ux-designer + frontend-developer, gate obrigatório de referência/tela alvo, worktree isolada, review automática pós-execução |
| `/devteam:seo` | Quality gate de SEO — seo-specialist (técnico, on-page, Core Web Vitals, dados estruturados, busca por IA (AEO/GEO)) |
| `/devteam:seo-guide` | Guia de SEO para um site ainda não construído, escrito a partir do briefing do cliente: intenções de busca e hipóteses de palavras-chave, arquitetura do site, orientação por página, tags de compartilhamento (Open Graph) em texto, dados estruturados, respostas de IA (AEO/GEO), medição e itens em aberto (seo-specialist) |
| `/devteam:fix` | Correção de bug — o bug é reproduzido antes; desenvolvedor(es) relevante(s) → test-specialist |
| `/devteam:refactor` | Refatoração — software-architect planeja, desenvolvedor(es) executam |
| `/devteam:architect` | Decisões de arquitetura e ADRs — software-architect; depois que você aprova o plano, continua em autopilot (`--attended` desativa) |
| `/devteam:autopilot` | Executa um plano aprovado enquanto você está fora: `start`, `resume`, `review`, `stop`. As perguntas são decididas ou estacionadas em um log que você revisa de manhã; nada é mesclado na sua branch base, implantado nem publicado, e só faz push quando você escolheu isso antes de sair. Os próximos passos são oferecidos como perguntas; os comandos digitados continuam funcionando |
| `/devteam:audit` | Análise profunda de módulo/área — backend-developer + frontend-developer + security-specialist + devops-specialist; salva relatório em `docs/audit/` |
| `/devteam:review` | Code review — code-reviewer + software-architect + security-specialist + qa-specialist; em uma PR/MR, rascunha um comentário para o responsável — ou aprova quando nada bloqueia — após sua confirmação. Quando você aplica os achados, revisa as correções por até 3 rodadas e para antes se uma rodada voltar limpa ou parar de progredir |
| `/devteam:qa` | Garantia de qualidade — qa-specialist; um resultado por cenário, e as telas são verificadas no navegador com capturas de tela, e vídeo quando necessário |
| `/devteam:release-qa` | QA de ponta a ponta de todas as features de uma release (local, staging ou produção) — qa-specialist |
| `/devteam:security` | Auditoria de segurança — security-specialist + software-architect |
| `/devteam:dba` | Trabalho de banco de dados — database-specialist + software-architect |
| `/devteam:devops` | Infraestrutura / CI/CD — devops-specialist |
| `/devteam:tester` | Apenas testes — backend-test-specialist + frontend-test-specialist |
| `/devteam:docs` | Documentação — technical-writer |
| `/devteam:pr` | Pull request — rascunha título + descrição, pede confirmação antes de criar; antes do push, pergunta com um quiz sensível a CI/CD (acompanhar Actions vs. só o push) quando o GitHub Actions está configurado |
| `/devteam:push` | Push — pergunta com um quiz sensível a CI/CD (acompanhar CI + auto-correção vs. só o push vs. outro) quando o GitHub Actions está configurado; faz push normalmente caso contrário |
| `/devteam:merge` | Merge — detecta um branch de trabalho fora do padrão e pergunta o alvo; detecta worktree/infra isolada e oferece commit + rebase + merge + teardown (recomendado) vs. commit + merge apenas vs. merge apenas; reforça rodar `/devteam:learn` caso ele não tenha sido executado desde o último commit |
| `/devteam:commit` | Commit — lê mudanças staged, registra em silêncio o conhecimento da sessão nos docs, agrupa por camada, escreve e executa commits |
| `/devteam:learn` | Captura de conhecimento — consolida decisões, padrões e descobertas da sessão em docs, wiki e ADRs, e então faz o commit automaticamente (declara o manifesto de commits no plano). `--auto` pula a pergunta de aprovação e limita o learn ao que a sessão, branch ou worktree atual tocou |
| `/devteam:rule` | Padronização — cataloga uma regra obrigatória de reuso (ex.: `/devteam:rule use o componente XPTO em todo o projeto`) em `docs/development/reuse-guidelines.md`, para que trabalhos futuros nunca a ignorem. Classificada como `code-pattern`, `path-convention`, `design-rule` ou `review-rule`, opcionalmente restrita a um caminho (`scope`) e com severidade `blocking` ou `advisory`; aplicada pelo gate de review e, para os tipos mecanizáveis, por um lint no Stop hook que cobre mudanças não commitadas |
| `/devteam:sync-rules` | Backfill — varre `docs/` em busca de convenções já documentadas em prosa mas nunca catalogadas em `reuse-guidelines.md`, e roda a rotina classify → propose → confirm → append do `/devteam:rule` para cada candidata, uma confirmação por vez. Sugerido após install/update e sinalizado pelo `/devteam:health-check` |
| `/devteam:explain` | Glossário sob demanda — explica um termo, sigla ou jargão que você viu na sessão. Ensina o conceito, não só o seu projeto: expande toda sigla com a tradução e cobre origem, o que é, o problema que resolve, como funciona, um exemplo na linguagem do seu projeto, com o que costuma ser confundido e quando usar; desenha um diagrama mermaid quando o termo é uma forma (um fluxo, uma troca entre partes, uma hierarquia, um ciclo de vida) e não apenas uma definição. Fecha oferecendo um quiz interativo |
| `/devteam:health-check` | Diagnóstico da instalação — detecta todos os provedores instalados (Claude / opencode / Codex) e verifica cada um, roda 14 verificações (symlinks, scripts, user data, config do provedor, CodeGraph, CLAUDE.md, .gitignore, preferências, notifier, credenciais, artefatos de memória, pré-requisito do Python, ferramentas auxiliares — instala as que faltarem, layout de docs) e fecha todo achado: corrige, pergunta com um quiz quando a correção exige consentimento (ex.: mover a documentação de `.claude/docs/`) ou entrega o passo exato que só você pode dar — um índice do CodeGraph ausente é construído, nunca pulado. Quase nunca apaga: o que não souber onde colocar vai para `.dev-team-agents/user-data/legacy/<data>/`, arquivos que acumulam conhecimento são adaptados no lugar nunca regenerados, e a única exceção é um `.pre-migration.bak` confirmado, cujo valor já está em `state.json` |
| `/devteam:adr` | Architecture Decision Record — roda `scripts/new-adr.sh` para criar um ADR numerado, e então o software-architect preenche o template |
| `/devteam:update` | Atualização — verifica se há uma nova release do dev-team-agents e a aplica |
| `/devteam:symlinks` | Reparo de symlinks — detecta o SO, repara links materializados como arquivos comuns e guia a correção quando o SO bloqueia symlinks nativos |
| `/devteam:version` | Checagem de versão — imprime a versão instalada do dev-team-agents no mesmo layout do banner de início de sessão; uma única chamada bash, sem spawn de agente, custo mínimo de token |
| `/devteam:insights` | Loop de otimização — métricas de custo, confiabilidade e review por agente, comando e versão do harness, a partir dos traces de execução de todos os projetos vinculados; pergunta sobre cada sugestão com evidência (planejar, dispensar, depois) e nunca muda o harness sozinho |
| `/devteam:status` | Snapshot do git status — branch/worktree, mudanças unstaged e staged, últimos 5 commits e totais em tabelas markdown formatadas; uma única chamada bash, sem spawn de agente, custo mínimo de token. `/devteam:status <nome-da-branch>` inspeciona essa branch em vez da atual |
| `/devteam:up` · `/devteam:down` | Ambiente local — `/devteam:up` sobe o ambiente exatamente como o projeto documenta (Docker, nativo, por serviço), reaproveitando o que já roda para este checkout e confirmando os comandos antes; `/devteam:down` para o ambiente sem remover volumes nem dados. `/devteam:down orphans` mostra a prévia das stacks de worktree isoladas cujo checkout não existe mais e só remove depois de confirmação. `/devteam:up docker` ou `/devteam:up local` escolhe o modo quando há mais de um documentado. Na primeira execução, o `/devteam:up` lê a documentação do projeto e, depois que o ambiente sobe sem erro, grava como ele roda em `.dev-team-agents/project.json`. O comando altera esse arquivo, mas não faz o commit por você. As execuções seguintes reaproveitam essa gravação até que uma fonte lida por ela mude. `/devteam:up refresh` lê a documentação de novo, e `/devteam:up forget` apaga as aprovações lembradas deste checkout. A primeira execução não pode lembrar a resposta, porque ainda não existe gravação; a seguinte oferece **Run and remember on this machine** (**Stop and remember on this machine** no `/devteam:down`). Subir e parar são aprovados separadamente. Uma aprovação lembrada roda sem perguntar enquanto os comandos forem os mesmos; qualquer mudança no que seria executado pergunta de novo. Passos de configuração, comandos arriscados, remoção de dados e um comando `make` que chega ao Docker Compose sempre perguntam. Os comandos são sempre exibidos antes de rodar, e a confirmação própria do provedor para subir e parar stacks do Docker continua. |
| `/devteam:teardown` | Limpeza do trabalho finalizado — branches com merge são removidas sem perguntar; worktrees, suas stacks Docker e seus processos depois de uma confirmação; volumes só em uma pergunta separada (mantidos por padrão); pastas temporárias de sessões, listadas com o tamanho, na mesma confirmação. Uma branch precisa de um pull request com merge ou de 7 dias parada, branches protegidas e tudo que está em uso ficam, e uma execução sem ninguém para responder apenas lista. O provider continua mostrando os próprios pedidos de permissão |

**Prévias de layout.** Um pedido que adiciona ou reformula o layout de uma tela recebe uma prévia visual antes de qualquer código. A prévia usa a primeira superfície que o modelo oferece: uma página Artifact privada no Claude Code; caso contrário, uma imagem de mockup, quando o modelo tem uma ferramenta de imagem; e, na falta das duas, uma prévia HTML local aberta em um navegador que o usuário consegue ver, que nunca sai da máquina. Alterações simples de rótulo ou texto não acionam a prévia. Os rascunhos ficam no diretório ignorado pelo git `.devteam-tmp/layout-preview/`; só uma prévia aprovada é commitada em `docs/design/previews/`, no layout de documentação de desenvolvimento (o layout gated usa as telas de design aprovadas no lugar). Veja [docs/providers.md](docs/providers.md#visual-preview-capability).

**Exemplos de uso:**

```
/devteam:plan adicionar exportação para PDF no relatório de abastecimento
/devteam:backend implementar o endpoint de exportação PDF
/devteam:review
/devteam:pr draft
/devteam:explain SPA, SSR, tenant, middleware
```

Os detalhes de tier de modelo, renderização por provedor e orquestração específica do Codex agora ficam em [Arquitetura do Harness](docs/harness.pt-BR.md).

---

### Executar uma cadeia de dependências de sprints

Quando um pedido seleciona duas ou mais sprints (`/devteam:sprint <escopo> --all`, vários números ou linguagem natural), cada sprint roda em um fork desta sessão, com o título `Sprint <n>: <nome da sprint>`. Esse é o padrão (`sprint_execution_strategy=native-forks`); uma sprint sozinha roda na sessão, a menos que você acrescente `--orchestrate`. Defina `sprint_execution_strategy=worktree` para manter o comportamento anterior de `--all`. Nenhuma superfície roda forks no Autopilot ainda, então esse tipo de pedido pergunta uma vez se você quer as forks com você presente ou as sprints rodando aqui no Autopilot. O mecanismo para forks no Autopilot (ADR-0135) vem desativado em todas as superfícies: quando uma superfície for habilitada, depois da sua prova ao vivo, os pedidos dela rodam as forks no Autopilot sem essa pergunta, cada fork armado por uma concessão de uso único da execução-pai. O Codex CLI não cria fork de sprint. A sessão mostra uma tabela, inicia as forks e responde às perguntas delas. A sessão principal cria as worktrees e faz a integração somente com o seu sim; as forks fazem commits apenas localmente. O pedido funciona no Claude, no opencode e no Codex; o fork depende de uma superfície que consiga criá-la.

O Claude Desktop, o Claude CLI e o opencode foram observados criando forks, dando título e respondendo a um fork. O Codex Desktop está comprovado apenas para criar um fork, e o Codex CLI não consegue executar uma sprint em um fork porque o sandbox bloqueia o commit. Quando um fork não puder ser criado, a sessão pergunta como continuar. O procedimento está em [sprint-orchestration](skills/shared/sprint-orchestration/SKILL.md).

Em uma execução atendida, cada merge precisa do seu sim. Depois de um merge, a sessão principal inicia as sprints do seu pedido que ficaram prontas e apenas oferece as demais. Depois de um merge confirmado, a sessão principal arquiva a sessão daquele fork, a menos que ela divida a worktree com outra sessão; a conversa é mantida. `Depends on sprints` registra os pré-requisitos; `Conflicts with` registra trabalhos que não podem executar juntos. Uma tarefa marcada como concluída não comprova que a sprint foi integrada. Push, PR e deploy têm permissões separadas. A execução existente com worktrees e subagentes continua disponível em todos os provedores.

A orquestração sem supervisão do Codex (`skills/shared/sprint-orchestration/references/unattended-codex.md`) é a única rota sem supervisão para forks, e continua restrita ao Codex. Ela exige registros de hooks que mostrem que cada filha foi admitida e uma resposta de consentimento que os hooks possam ver; sem eles, a execução não começa. A integração local só é autorizada nesse fluxo sem supervisão. O [teste nativo](docs/development/sprint-fork-native-smoke.md) confirmou o isolamento dos forks, mas não observou os hooks locais necessários na interface Desktop testada, então a execução sem supervisão continua bloqueada nela.

## Agentes

O time tem **18 agentes** cobrindo todo o ciclo de vida. Detalhes completos na [Referência de Agentes](docs/agents.md).

Os agentes respondem em linguagem simples: a resposta vem primeiro, com palavras comuns e sem narração passo a passo. Agentes e comandos não imprimem mais o run banner. O modelo vê apenas um conjunto permitido de skills na listagem; as demais skills continuam carregando pelo caminho. No opencode, a mudança na listagem ainda não foi confirmada em tempo de execução.

**Planejamento & arquitetura**

| Agente | O que faz |
|--------|-----------|
| `product-analyst` | Protagonista do planejamento — transforma um pedido em um documento de requisitos **de negócio** fechado, pronto para virar sprints |
| `orchestrator` | Coordenador de alto nível que roda **como a sessão principal** (nunca é disparado como sub-agente): encaminha o trabalho aos especialistas, faz a ponte entre eles e você, e supervisiona o que eles entregam. Iniciado por `/devteam:orchestrate`, pelo seletor de agentes do opencode ou pela preferência `orchestrator_default` (Claude Code) |
| `software-architect` | Design de sistema, trade-offs, contratos de API, padrões de projeto e ADRs |
| `database-specialist` | Modelagem de esquema, migrations e otimização de queries |

**Implementação**

| Agente | O que faz |
|--------|-----------|
| `backend-developer` | Código server-side — APIs, serviços, regras de negócio |
| `frontend-developer` | Código client-side — telas, componentes, fluxos de UI |
| `mobile-developer` | Features mobile — React Native, Expo, Flutter, iOS/Android nativo; já constrói o que a revisão da App Store e do Google Play exige (exclusão de conta, purpose strings, billing da loja, privacy manifest) |
| `ui-ux-designer` | Design system, fluxos de UX e decisões visuais |
| `seo-specialist` | Quality gate de SEO — técnico, on-page, Core Web Vitals, dados estruturados, busca por IA (AEO/GEO) |
| `devops-specialist` | CI/CD, Docker, infraestrutura e scripts de deploy |

**Qualidade & revisão**

| Agente | O que faz |
|--------|-----------|
| `code-reviewer` | Revisor de entrada — roteia para os revisores de backend/frontend e sintetiza um único veredito |
| `backend-reviewer` | Revisão estrutural profunda de mudanças no backend |
| `frontend-reviewer` | Revisão estrutural profunda de mudanças no frontend |
| `qa-specialist` | Valida comportamento do produto, fluxos de usuário e risco de regressão; verifica telas no navegador com capturas de tela, e vídeo quando necessário; numa release iOS ou Android, audita o app contra as regras de revisão da App Store e do Google Play antes do envio |
| `security-specialist` | Auditorias de segurança, análise de vulnerabilidades, questões OWASP |
| `backend-test-specialist` | Escreve e mantém testes de backend |
| `frontend-test-specialist` | Escreve e mantém testes de frontend |

**Habilitação**

| Agente | O que faz |
|--------|-----------|
| `technical-writer` | Docs, changelogs, runbooks, release notes e descrições de PR |
| `setup-assistant` | Configura o dev-team-agents para um projeto e roda health checks |

---

## Como Usar os Agentes

Os agentes são invocados pelo papel no seu prompt:

```
"Como o product-analyst, analise este PRD: [documento]"
"Como o software-architect, defina a arquitetura para este projeto."
"Como o backend-developer, implemente [tarefa]"
"Como o code-reviewer, revise as mudanças em [arquivos]."
```

---

## Tarefas Comuns

Escolha o command que corresponde ao seu objetivo — o tratamento de ciclo de vida (novo projeto, correção de bug, manutenção, código herdado, patch de segurança) agora está embutido nos agentes, sem necessidade de um command de workflow separado.

| Objetivo | Command |
|----------|---------|
| Planejar uma feature / novo projeto | `/devteam:plan` |
| Corrigir um bug | `/devteam:fix` |
| Refatorar | `/devteam:refactor` |
| Auditoria / patch de segurança | `/devteam:security` |
| Decisão de arquitetura, mudança em código herdado/manutenção | `/devteam:architect` |
| Trabalho noturno ou sem supervisão em um plano aprovado | `/devteam:autopilot` |
| Revisão de código antes do merge | `/devteam:review` |

Cada preocupação específica de escopo (design, fullstack, mobile, refactor, review) é tratada pelo seu command dedicado `/devteam:<scope>`, que delega para o agente certo — sem diretório de workflows separado.

---

## Commitando a Instalação

Como o `install.sh` baixa um tarball (não faz git clone), `.dev-team-agents/` não tem pasta `.git` aninhada. **Commite diretamente** para que todo o time receba os agentes no `git pull`:

```bash
git add .dev-team-agents/ .claude/agents/ .claude/skills/ .claude/commands/ .claude/settings.json
git commit -m "chore: add dev-team-agents"
```

Isolamento com worktree, thresholds de notificação, idioma e outros ajustes locais de runtime agora ficam em [Preferências do Usuário](docs/user-preferences.pt-BR.md).

`devteam bind`, `sync`, `update` e `doctor` criam `.dev-team-agents/credentials.local.json` a partir do template quando ele não existe e o git o ignora; nunca sobrescrevem o arquivo (ADR-0077). Para a estrutura de acesso a staging/produção, veja [Referência de Credentials](docs/credentials.local.pt-BR.md).

---

## Memória dos Agentes

Agentes iniciam cada sessão sem memória das anteriores. Cinco camadas minimizam a perda de contexto, cada uma guardando um tipo de coisa:

| Camada | Onde | Guarda | Vida útil |
|--------|------|--------|-----------|
| Estrutural | `docs/project.md`, `docs/development/` | Stack, arquitetura, padrões | Reescrita — sempre descreve o agora |
| Episódica | `<memory-dir>/session-summary.md` (pointer em `.dev-team-agents/memory-dir`) | O que aconteceu, em ordem; compactações interativas acrescentam checkpoints limitados de seis campos; Codex remote-v2 usa uma chamada isolada somente com conteúdo público e registra uma ocorrência incompleta se ela falhar | Expira em ~30 dias; entradas legadas continuam legíveis |
| Semântica | `docs/wiki/` | O que não dá para deduzir do código | Permanente; substituída, nunca apagada |
| Decisional | `docs/development/adrs/` | Por que uma escolha difícil de reverter ou com trade-off foi feita | Permanente e imutável |
| Mecânica | `.codegraph/` (plugin CodeGraph) | Onde as coisas estão no código | Regenerada |

**Uma pergunta decide onde algo vai: dá para deduzir isso lendo o código?** Se sim, não é escrito em lugar nenhum — essa regra é o que impede a memória de virar uma segunda fonte de verdade que envelhece e passa a contradizer o repositório.

- **Resumo de sessão** — escrito ao final de qualquer sessão com arquivos alterados; um hook `Stop` enforça. Antes de entradas antigas serem removidas, os agentes verificam se as decisões nelas chegaram a virar ADR ou entrada de wiki, e avisam quais não viraram em vez de descartá-las em silêncio.
- **`devteam memory`** — grava e lê o resumo de sessão pela CLI: `devteam memory add` (JSON na entrada padrão), `search`, `show --latest`, `transcript <id>` (os turnos da sessão que gravou uma entrada, com dados sensíveis mascarados) e `status`. O início de sessão mostra uma linha `Last session on this branch` que aponta para `devteam memory show`. A rotação roda na próxima gravação feita pelo módulo, então o arquivo não precisa ser aparado à mão quando a CLI está disponível.
- **Wiki** — `docs/wiki/README.md` é um índice por palavra-chave, uma linha por entrada. Os agentes fazem grep nele para a tarefa atual e abrem só o que casar, então um wiki com 200 entradas custa o mesmo no startup que um com 5.
- **ADRs** — crie um com `bash .dev-team-agents/scripts/new-adr.sh "título"`. Ele segue uma série já existente em `docs/adr/`, mostra o diretório com `--dir` e adiciona a linha do ADR ao índice de ADRs (`README.md` nesse diretório). Os índices da wiki e de ADRs são verificados ao fim de cada sessão que os tocou. Um ADR pode nomear os caminhos que governa numa linha `**Applies to:**`; quando uma sessão altera um deles, o agente é lembrado de reler esse ADR ([ADR-0039](docs/development/adrs/0039-adrs-declare-the-paths-they-govern-and-a-stop-hook-names-them-when-those-paths-change.md)).
- **`/devteam:learn`** — promove o que a sessão aprendeu da camada episódica para as duráveis.

Nada nesse sistema apaga conhecimento automaticamente. A camada episódica é a única exceção, por design, e a verificação de promoção acima é o que a protege.

## O que o agente recebe automaticamente

Hooks colocam algumas linhas curtas na frente do agente sem que ninguém peça. Cada uma vem dos próprios registros do projeto, e cada uma pode ser desligada com `devteam prefs set <chave> false --scope project` (o `.dev-team-agents/resolved/preferences.json` gerado é reescrito a partir das suas camadas de preferências, então não o edite):

| Quando | O que chega | Desligar |
|--------|-------------|----------|
| Você envia um prompt | Até 5 ponteiros para os ADRs, entradas da wiki e regras de reuso cujas palavras-chave casam com o prompt: um caminho e uma linha "leia quando", nunca o corpo ([ADR-0048](docs/development/adrs/0048-a-context-hints-channel-and-deterministic-per-prompt-recall-from-the-retrieval-indexes.md)) | nenhum (o opt-out foi removido) |
| Você roda `/devteam:pr` ou `/devteam:push` | `devteam check` compara antes o diff da branch com os ADRs aceitos e as regras de reuso da branch base. Um conflito pede para corrigir, justificar no corpo do PR ou abortar ([ADR-0049](docs/development/adrs/0049-devteam-check-compares-a-branch-diff-with-base-branch-decisions-before-a-pr.md)) | `check_active: false` |
| Um comando de shell falha e uma nova tentativa depois dá certo | Na próxima falha desse comando: "isto falhou antes; o que resolveu". O ledger é local da máquina ([ADR-0051](docs/development/adrs/0051-a-machine-local-repair-ledger-turns-repeated-command-failures-into-hints.md)) | `repair_hints_active: false` |
| Você edita um arquivo que um colega alterou numa branch não mergeada | Um aviso com o nome da branch e do autor ([ADR-0052](docs/development/adrs/0052-teammates-unmerged-branches-are-cached-locally-to-warn-about-overlapping-edits.md)) | `branch_overlap_active: false` |

Claude Code e Codex mostram a dica de reparo ou de sobreposição logo após a chamada da ferramenta. O opencode a mostra no próximo prompt.

**Minerando o seu histórico.** Quando `/devteam:setup` integra um projeto novo, ele pode propor regras a partir de duas fontes: correções que você repetiu em pelo menos dois dias diferentes, e threads de review em PRs já mergeados que o autor resolveu. Cada candidata precisa do seu sim. Nada é escrito sem ele ([ADR-0050](docs/development/adrs/0050-setup-mines-local-session-transcripts-and-pr-review-threads-into-proposed-rules.md)). Você também pode listar os candidatos com `devteam mine sessions` e `devteam mine reviews`.

---

## Plugins

Integrações opcionais declaradas por manifests. A seção **Plugins**, no grupo **Extensions** da barra
lateral ao lado de **Integrations** (escopo All projects), gerencia **RTK** e **Context Mode**. Instalar baixa a ferramenta gerenciada uma vez; ativar ou
configurar vale para todos os projetos vinculados nesta máquina, incluindo vínculos futuros.
**CodeGraph** permanece na aba **Plugins** de cada projeto. Instalação e ativação continuam separadas.

Os cards abrem detalhes com requisitos, compatibilidade, referências e controles. A instalação
mostra progresso, verificação e um resultado persistente; falhas ficam visíveis com opção de tentar
novamente. Caminhos e links longos quebram linha dentro do modal.

Plugins globais vêm do core atual do store; os plugins do projeto seguem o core selecionado para
ele. Recompilar o app não atualiza nenhum dos catálogos. Para plugins ainda não publicados, instale
uma nova pré-release de desenvolvimento e selecione o core apropriado. Um projeto fixado em um
runtime antigo pode precisar de atualização para aplicar um plugin global; a reconciliação informa
esses projetos.

**CodeGraph** — indexa o código num grafo local (`.codegraph/`, ignorado pelo git) e o serve aos agentes por um servidor MCP que mantém o índice atualizado enquanto a sessão roda. Ativá-lo adiciona o servidor `codegraph` em todo provedor ao qual o projeto está vinculado (`.mcp.json`, `.opencode/opencode.json`, `.codex/config.toml`), com a telemetria desligada:

```bash
devteam tools install codegraph         # o bundle de release fixado e conferido pelo sha256
devteam plugin enable codegraph         # escreve o servidor MCP em cada provedor vinculado
devteam plugin run codegraph index      # constrói o índice agora
devteam plugin global install rtk  # instala uma vez, sem ativar
devteam plugin global enable rtk   # aplica a todos os projetos vinculados nesta máquina
```

Ativá-lo também grava uma seção curta do CodeGraph no `CLAUDE.md` e no `AGENTS.md`, entre marcadores `<!-- devteam:plugin codegraph -->`, para todo agente saber que o índice existe; desativar remove essa seção. Reinicie a sessão do agente depois, para ela carregar o servidor. Um plugin pode declarar um servidor MCP e um arquivo de instruções no manifest, e `bind`, `sync` e `unbind` mantêm os dois em dia em todos os provedores ([ADR-0075](docs/development/adrs/0075-plugins-declare-mcp-servers-and-codegraph-replaces-graphify.md), [ADR-0083](docs/development/adrs/0083-plugins-declare-an-instruction-block-written-into-each-provider-s-instruction-file.md)).

O plugin Graphify foi removido. Um projeto que o tinha ativado mantém o `plugin-settings/graphify.json` e o `graphify-out/`; `bind`, `sync` e `doctor` avisam e apontam para o CodeGraph. Quando o CodeGraph é ativado, a linha `GRAPHIFY:` sai da seção `## dev-team-agents` e o `graphify.json` vai para a quarentena; o `graphify-out/` nunca é tocado.

RTK e Context Mode pertencem a **Economia de tokens**, e CodeGraph a **Inteligência de código**.
As configurações globais são locais à máquina. Configurações anteriores dos projetos são preservadas;
ler o catálogo nunca expande uma ativação de projeto para todos os demais. Uma configuração global
explícita tem precedência. Mudanças globais reutilizam os escritores canônicos dos provedores e
informam os projetos que não puderam ser reconciliados, sem anunciar sucesso completo. O Context
Mode mantém um contexto separado por projeto; não instala hooks nativos nem promete continuidade
de sessão. A instalação gerenciada aceita apenas a ferramenta fixada no manifest, nunca um comando
arbitrário de download ou um instalador global do upstream. Um requisito ausente que a CLI associe a uma ferramenta fixada pode ser reparado com `devteam plugin install <nome> --requirement <binário>`, inclusive pelo app desktop. O app nunca executa o texto de `install_hint`. Resultados `failed`, `skipped` ou `missing` continuam sendo falhas e podem ser tentados novamente. Corrigir um requisito não deixa o plugin pronto enquanto outro estiver ausente. Cópias existentes do CodeGraph encontradas no `PATH` continuam válidas. A ação de índice trata o launcher `.cmd` do Windows, sem exigir a troca para PowerShell. Veja [plugins/README.md](plugins/README.md)
para autoria e uso da CLI.

---

## Skills de Terceiros

Skills da comunidade vendorizadas para os agentes de design, de frontend, de escrita e de segurança, mantidas separadas das skills do próprio framework em `skills/third-party/` e entregues em toda instalação, em todo provider:

| Skill | Upstream | Licença | Usada para |
|---|---|---|---|
| `ui-ux-pro-max` | [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | MIT | Direção visual, paletas, pares de fontes, design systems |
| `impeccable` | [pbakaus/impeccable](https://github.com/pbakaus/impeccable) | Apache-2.0 | Crítica, auditoria e polimento de telas existentes (só instruções) |
| `emil-design-eng` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Animação, interações e sensação dos componentes ao construir UI; a revisão de motion vai para o `improve-animations` |
| `improve-animations` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Revisar, acelerar, encontrar e remover motion; o modo `interrupt` corrige como o motion se comporta quando o usuário o interrompe |
| `choreograph` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Vários elementos em movimento juntos: sequência, sobreposição, interrupção e timeline |
| `review-animations` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Descontinuada na 2.63.0: use o `improve-animations` (`review` / `performance`). Continua entregue sem alterações; removida na 2.64.0 |
| `break-ui` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Teste da UI com dados extremos realistas |
| `mobile-native` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Web app com cara de nativo no celular |
| `animation-performance` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Descontinuada na 2.63.0: use o `improve-animations` (`review` / `performance`). Continua entregue sem alterações; removida na 2.64.0 |
| `stop-slop` | [hardikpandya/stop-slop](https://github.com/hardikpandya/stop-slop) | MIT | Remover padrões de escrita de IA de descrições de PR, comentários de review, release notes e READMEs |
| `security-audit` | [cloudflare/security-audit-skill](https://github.com/cloudflare/security-audit-skill) | MIT | Revisão de vulnerabilidades a partir do código-fonte e auditorias de segurança completas da base de código |
| `modern-web-guidance` | [GoogleChrome/modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance) | Apache-2.0 | Guias da plataforma web: componentes nativos, CSS, formulários, performance, segurança no cliente (só os guias) |

`ui-ux-designer`, `frontend-developer` e `frontend-reviewer` carregam a que a tarefa pede por meio de `skills/design/third-party-design-skills/SKILL.md`. O `technical-writer` e o comentário de review de PR carregam o `stop-slop` por meio de `skills/shared/third-party-writing-skills/SKILL.md`, que o mantém fora de arquivos de regra, mensagens de commit, ADRs e specs e desliga as proibições do upstream que conflitam com eles: `always`/`never`, advérbios, voz passiva e travessões. O `security-specialist` carrega o `security-audit` como orientação por meio de `skills/security/third-party-security-skills/SKILL.md`; uma auditoria completa, com caçadores em paralelo e verificadores independentes, roda só a partir do `/devteam:security`, que pergunta antes de gastar o orçamento de agentes, e os dois validadores dela só rodam com um Node já instalado. O `frontend-developer`, o `frontend-reviewer` e o `security-specialist` leem o guia do `modern-web-guidance` que a tarefa pede por meio de `skills/architecture/third-party-web-skills/SKILL.md`. A ferramenta de linha de comando dele não é entregue e um hook recusa sua execução, porque é um pacote sem versão fixada que reporta uso a quem o publica; um recurso que não é Baseline Widely available segue a linha `**Browser Support:**` do seu projeto ou, na falta dela, o fallback do guia. Por baixo dessa camada, todo agente segue a skill própria do framework `skills/shared/ai-writing-signs/SKILL.md` para prosa lida por pessoas, em qualquer idioma: regras do que nunca produzir, montadas a partir do catálogo da Wikipédia de sinais de texto gerado por IA, incluindo citações inventadas e tokens de chatbot vazados. As regras e o design system do seu projeto continuam valendo primeiro. Cada skill é fixada por commit e hash de conteúdo em `skills/third-party/sources.json`. O `impeccable` vem só com as instruções: o launcher dele, que baixa um binário, não é incluído. Se o seu projeto já tem uma cópia própria de uma dessas skills em `.claude/skills/`, o bind mantém a sua e avisa. Detalhes: [skills/third-party/README.md](skills/third-party/README.md) e [ADR-0047](docs/development/adrs/0047-third-party-skills-are-vendored-apart-from-the-framework-s-own-and-pinned-by-commit-and-content-hash.md).

---

## Coexistência & Customização

Overrides no nível do projeto, regras de precedência e orientações de customização agora ficam em [Arquitetura do Harness](docs/harness.pt-BR.md).

---

## Solução de Problemas

**Agentes não são reconhecidos pelo CLI** — verifique se o symlink existe: `ls .claude/agents/dev-team/` (Claude Code), `ls .opencode/agents/` (opencode), `ls .codex/agents/` (Codex CLI). Se faltando, rode o instalador daquele provedor novamente a partir da raiz do projeto.

**Skills não são carregadas** — verifique se `.claude/skills/` (ou `.opencode/skills/`, `.codex/skills/`) contém symlinks. Rode o instalador para restaurar links quebrados.

**Windows: o dev-team inteiro some (sem `/devteam:*`, sem agentes, sem skills)** — no Windows sem o Modo de Desenvolvedor, o git/MSYS grava os symlinks como arquivos-texto de ~62 bytes: os links de `.claude/` na instalação do Claude Code e o link de `skills/` dentro de `.opencode/` ou `.codex/` nos demais provedores. O `ls -la` do `git-bash` ainda os mostra como `lrwxrwxrwx`, mas o CLI enxerga arquivos comuns, então nada carrega. Confirme com `test -L .claude/commands/devteam && echo link || echo quebrado`. Repare a árvore do Claude rodando `bash .dev-team-agents/scripts/fix-symlinks.sh` — ele repara automaticamente quando possível e, caso contrário, imprime três opções: (1) ativar o **Modo de Desenvolvedor** (Configurações → Sistema → Para desenvolvedores — recomendado, sem admin), (2) rodar `git config core.symlinks true && git checkout -- .claude` uma vez em um **PowerShell elevado**, ou (3) executar o **seu CLI como administrador** (feche-o por completo antes, incluindo o ícone na bandeja). Para opencode e Codex, rode novamente o instalador daquele provedor assim que os symlinks nativos estiverem habilitados. Reinicie o seu CLI após reparar para ele reindexar o dev-team. Se o `fix-symlinks.sh` imprimir `[DEVTEAM:SYMLINK_COMMIT_NEEDED]`, a correção funcionou localmente mas o blob commitado ainda é um arquivo comum — rode `git add`/`git commit` nos caminhos listados, ou os mesmos links quebram de novo no próximo checkout, pull, ou em um clone novo de um colega.

**Verificação de atualização parece travada / não dispara** — a checagem roda uma vez por sessão a partir do `SessionStart` (`scripts/hooks/session-start.sh`), não a cada tool call. Verifique se `.dev-team-agents/user-data/state.json` é um arquivo gravável (não um diretório) e se `session-start.sh` é executável — a chave `last_update_check` agora vive lá.

**As notificações e o quadro de tarefas chegam ao app desktop.** Nenhum provider mostra ao usuário a saída de um hook (a do `SessionStart` vira contexto do modelo, a do `Stop` não é exibida), então os hooks capturam atualizações de tarefas e enfileiram as notificações — janela de contexto, trabalho sem commit, docs desatualizados, atualizações, a dica do dia. Os avisos nativos usam `Notification.IM` no Windows ou `Ping` no macOS; volume e foco do sistema continuam mandando, e Pause silencia banner e som. O app desktop mostra:
- **Notificações** como alertas do sistema, inclusive com a janela fechada, com o título `<projeto> | Dev Team Agents` (ou `Dev Team Agents` numa atualização). Um clique no aviso de atualização mostra o botão **Update now**; um clique em "health check nunca executado" abre o projeto e roda a verificação. Uma sessão que para esperando sua resposta ou aprovação também gera uma, em todo provider. Catálogo completo: [docs/notifications.pt-BR.md](docs/notifications.pt-BR.md)
- **Quadro** — visualização Kanban de todas as tarefas que os agentes criam, de todos os projetos vinculados, com tempo gasto em cada etapa, quando cada tarefa foi criada e, depois de concluída, quando terminou; o card Direct work leva o título da sessão e acompanha as renomeações. Sessões são capturadas automaticamente pelos hooks para Claude Code, Codex e opencode; passos de planos aprovados e agentes disparados viram tarefas ali (agentes built-in e de revisão/QA excluídos; no Codex, os passos do plano exigem `[tools.update_plan] enabled = true`, o que o `devteam doctor` verifica), e o que a própria sessão faz entra num único card **Direct work** por sessão, listando os prompts que o originaram — em andamento quando altera algo (uma edição, um commit), em A fazer quando só lê (uma verificação, uma busca), escondido depois de um tempo configurável se ninguém der continuidade. O quadro é somente leitura. O quadro de um projeto tem cinco colunas lado a lado — A fazer, Em andamento, **Em Revisão**, **PR/MR Criado**, Concluído — numa linha que rola na horizontal quando a janela é estreita; uma tarefa entra em **Em Revisão** só quando uma revisão é disparada, mostra ali seus achados de revisão e sai quando a revisão passa ou seus achados são corrigidos; entra em **PR/MR Criado** quando um PR ou MR é feito. As tarefas mostram badges de PR/MR (clicáveis) e badges de issue (Jira, GitHub — clicáveis) que linkam ao seu tracker. Equivalente CLI: `devteam tasks list` e `watch`.

A janela **About Dev Team Agents** do app desktop mostra separadamente as versões do app, Electron, CLI, harness e contrato JSON. Ela procura uma release `app-v*` sempre que é aberta. Um build empacotado e assinado pode baixar a atualização verificada e reiniciar para instalá-la; um beta não assinado pode descobrir uma versão nova, mas mantém a instalação manual. Essa atualização do aplicativo é independente de `devteam update`, que atualiza o store do harness.

Sem o app, as notificações e registros de tarefas esperam na fila: `devteam notifications list` e `devteam tasks list` as mostram. Detalhes: `CLAUDE-md/notifications.md`.

**O `setup-assistant` rodou, mas a seção `## dev-team-agents` está ausente do CLAUDE.md** — diga ao seu CLI: `"Como o setup-assistant, a seção dev-team-agents está faltando no CLAUDE.md — por favor adicione-a."`

**Um agente executou sem apresentar um plano primeiro** — verifique seu CLAUDE.md de projeto por alguma instrução que conflita com o plan mode.

**Windows: `devteam update` falha com FileNotFoundError em um caminho longo** — o `tarfile` do Python não consegue gravar um caminho com mais de 260 caracteres dentro de `%TEMP%` no Windows, e as versões 2.50.0 a 2.54.0 incluíram um arquivo cujo caminho atingiu esse limite. Execute isto em um shell MSYS2 ou Git Bash para apontar a pasta temporária para um diretório curto: `mkdir -p /c/t && TMPDIR='C:\t' TEMP='C:\t' TMP='C:\t' devteam update`. Como alternativa, defina `HKLM\SYSTEM\CurrentControlSet\Control\FileSystem\LongPathsEnabled` como `1` como administrador e depois abra um novo shell; isso só funciona com um Python compatível com caminhos longos, como as builds do python.org. Detalhes: `docs/wiki/windows/python-tarfile-hits-max-path.md`.

**Meus projetos sumiram do app desktop ou do `devteam list`** — ids de máquina criados antes da CLI 2.56.0 podiam ser emitidos de novo sempre que o app e o terminal resolviam o nome do computador de formas diferentes. Assim, um mesmo computador pode ter vários conjuntos de registros (`data/machines/<id>/`), cada um com alguns dos seus projetos. Nada foi perdido; os registros estão sob outros ids. Para recuperar:

1. Faça um backup do store antes: `devteam export --all --to <caminho>`. Rode `devteam path` para ver a localização do store.
2. Rode `devteam doctor`. Ele avisa apenas sobre um conjunto de registros que tenha algo que esta máquina pode recuperar: um projeto que ela não tem, ou uma sessão quando esta máquina não tem nenhuma. Conjuntos vazios e conjuntos sem nada que esta máquina não tenha são contados na linha OK e não exigem ação. Um conjunto cujo registro não pode ser lido ainda avisa se tiver uma sessão e esta máquina não tiver nenhuma.
3. Rode `devteam machine adopt <id>` para o conjunto que contém a maior parte dos seus projetos.
4. Para cada outro conjunto, rode `devteam machine merge <id>`. Isso é uma simulação e não grava nada. Leia o plano e depois rode `devteam machine merge <id> --apply` para copiar. O merge nunca apaga, move nem sobrescreve; um registro em conflito é informado e ignorado.
5. Rode `devteam sync --all`. Os projetos copiados mantêm ponteiros para o conjunto antigo até o sync rodar.

Referência: `CLAUDE-md/cli.md`, os comandos `machine`.

**Uma ferramenta de IA não consegue rodar um workflow sozinha no Windows** — o app desktop e o `devteam workflow run` rodam um workflow sem supervisão apenas dentro de uma sessão limitada. O Claude Code não consegue fazer isso no Windows nativo, porque não tem sandbox ali. O opencode não consegue fazer isso em nenhum sistema, porque recusa os comandos de shell que o devteam precisa. As duas ferramentas funcionam normalmente em uma sessão de terminal. Para rodar um workflow sem supervisão no Windows, use o Codex, que tem sandbox próprio no Windows e precisa de uma configuração única que o app mostra, ou rode o comando do workflow em uma sessão de terminal do Claude Code ou do opencode. Antes de uma sessão do Codex no Windows, o devteam verifica se o sandbox consegue ler o harness do devteam. Quando não consegue, a execução para antes da sessão e informa a pasta. `devteam store access --repair` dá ao grupo do sandbox do Codex acesso de leitura à pasta `core` do devteam e às duas pastas de trabalho que a verificação pré-execução e uma execução de ferramenta sem projeto usam. Também dá permissão para ler os atributos das pastas acima delas, e nada mais na pasta de dados. `devteam store access` sozinho apenas informa. O botão **Reparar acesso** do app roda o mesmo comando depois de uma confirmação. Se o reparo não informar sucesso, rode a ferramenta em um projeto sem a verificação. Como alternativa para uma execução em projeto, `devteam bind --mode copy` mantém uma cópia do harness dentro do projeto, onde o sandbox consegue lê-la. O modo copy vale só para execuções em um projeto vinculado, não para uma verificação pré-execução nem para uma execução de ferramenta sem projeto, e ocupa espaço em disco: cada sync move as cópias antigas para uma quarentena que ninguém esvazia (ADR-0137).

**Uma pasta chamada `.dev-team-agents` foi vinculada como projeto** — a pasta do harness não é a raiz de um projeto. Desvincule pelo id, porque a forma por caminho recusa essa pasta: rode `devteam list` para achar o id e depois `devteam unbind --project-id <id>`. Vincular uma pasta `.dev-team-agents` agora vincula a pasta pai. O vínculo é recusado quando esse pai é a sua pasta pessoal ou a raiz do sistema de arquivos.

**O app desktop não consegue verificar atualizações, ou está somente leitura (Windows)** — a verificação pode falhar com uma mensagem de limite de requisições do GitHub quando muitas requisições saem da mesma rede. As mensagens de erro e de somente leitura do app incluem um link para a página de releases. Baixe o instalador do novo app nessa página e execute-o. Builds sem assinatura são publicadas como pré-releases, e o app verifica a trilha de pré-releases para elas.

---

## Telemetria Anônima (BETA)

O dev-team-agents pode coletar **dados de uso anônimos e agregados** para nos ajudar a entender quais agentes e comandos são mais valiosos. **Fica desativado a menos que você o ative.**

**Consentimento:** o instalador pergunta uma única vez, na primeira instalação, abrindo seu terminal diretamente — então o prompt aparece até no caminho `curl … | bash`. Responder `n`, não responder em 60 segundos, definir `DEVTEAM_NONINTERACTIVE=1` ou não ter terminal algum deixam tudo **desativado**. Nada é enfileirado ou enviado enquanto o `preferences.json` não disser `"telemetry": true`.

**O que é coletado** (somente quando ativado): nomes de agentes/comandos, eventos de instalação e atualização, contagem de sessões, família de SO e versão instalada. Nenhum código, caminho de arquivo, nome de projeto ou dado pessoal é coletado.

**Mude a qualquer momento** — num projeto vinculado com `devteam bind`, pelas configurações do projeto no app desktop ou com `devteam prefs set telemetry false --scope project` (`true` para ativar). Uma instalação v2 ainda não vinculada continua lendo `.dev-team-agents/user-data/preferences.json`; o `devteam bind` importa esse arquivo para as preferências do projeto e o move para fora do projeto:

```json
{ "telemetry": false }
```

Detalhes completos em [PRIVACY.md](PRIVACY.md).

---

## Contribuindo

1. Faça um fork do repositório
2. Crie uma branch: `fix/agent-name-improvement` ou `feat/new-skill`
3. Siga os padrões de autoria em `CLAUDE.md`
4. Abra um PR com uma descrição clara do que mudou e por quê

---

## Biblioteca de Referências Visuais

Uma biblioteca de 800 referências de sites para 20 segmentos de negócio e 60 efeitos de animação, entregue como a skill `visual-reference-library` a todo projeto vinculado, em todo provider. Os efeitos ficam na pasta `efeitos/` da skill; as ferramentas de efeito e a página de demonstração ficam no repositório. `ui-ux-designer` e `frontend-developer` a usam em sites públicos que ainda não têm direção visual, e ela vale menos que os fatos do próprio cliente. As notas estão em pt-BR. A licença MIT do repositório cobre nosso texto e nossos efeitos; ela não cobre os trabalhos de terceiros linkados nas referências, que continuam com seus autores.

## Licença

MIT
