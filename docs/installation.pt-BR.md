# Instalação — Opções Avançadas

Este documento cobre pin de versão, atualizações, configuração de idioma, atualizações automáticas e ajuste de notificações. Para o install de uma linha, veja o [README](../README.pt-BR.md#como-instalar).

> **Escopo — a instalação do Claude Code** (`scripts/install.sh`). Caminhos específicos do Claude como `.claude/` e `.claude/settings.json` estão corretos aqui e não são o único caminho de instalação. Para os demais CLIs suportados, veja [install-opencode.md](install-opencode.md) e [install-codex.md](install-codex.md).

---

## Instalar uma Versão Específica

```bash
curl -sSL https://raw.githubusercontent.com/Dev-Toolbelt/dev-team-agents/main/scripts/install.sh | bash -s v1.0.0
```

Substitua `v1.0.0` por qualquer tag publicada. As tags disponíveis estão listadas na [página de releases do GitHub](https://github.com/Dev-Toolbelt/dev-team-agents/releases).

---

## Atualizar para a Versão Mais Recente

Após o primeiro install, atualize executando:

```bash
.dev-team-agents/scripts/update.sh
```

O script baixa o tarball da versão mais recente, substitui o diretório do pacote e recria os symlinks. Seu diretório `user-data/` nunca é tocado durante atualizações.

---

## Pin de Versão Específica / Downgrade

```bash
.dev-team-agents/scripts/update.sh v1.0.0
```

Passe qualquer tag de versão para instalar exatamente aquela versão, independentemente do que está instalado atualmente.

---

## Configuração de Primeira Execução

Após instalar a CLI, configure seu primeiro projeto com:

```bash
devteam start
```

Este comando:
1. **Detecta** sua máquina (git, Python, provedores instalados)
2. **Sugere** um tipo de projeto (novo, inacabado, manutenção)
3. **Configura o projeto** com os padrões e mostra os cinco comandos para começar e uma primeira tarefa somente leitura (`audit` ou `review`) para rodar no seu provedor

Todos os valores detectados podem ser substituídos com flags:
- `--path <dir>` — diretório do projeto (padrão: diretório atual)
- `--provider claude|opencode|codex` — substitui a CLI provider detectada
- `--type new|unfinished|maintenance` — substitui a sugestão de tipo de projeto

**Para inspecionar o que seria detectado sem executar a configuração:**

```bash
devteam detect [--path <dir>]
```

Isso relata a stack, provedores na sua máquina, provedores que o projeto usa e o tipo de projeto sugerido, tudo em JSON quando `--json` é passado.

**Para verificar apenas os pré-requisitos da máquina:**

```bash
devteam doctor --machine
```

Isso relata git, Python e provedores, cada um com um comando `fix` quando necessário e um flag `auto_fixable`. O app desktop oferece um botão "Corrigir" apenas para findings auto_fixable.

---

## Onde ficam as preferências

Cada configuração abaixo é uma chave do schema de preferências (`scripts/lib/preferences-defaults.json`). Onde você a altera depende de como o projeto foi instalado:

- **Um projeto vinculado com `devteam bind`** — as preferências seguem a cascata defaults → global → projeto, a camada do projeto fica no store e os agentes leem o arquivo gerado `.dev-team-agents/resolved/preferences.json` (nunca edite esse arquivo; o próximo `bind`/`sync` o reescreve). Altere um valor com:

  ```bash
  devteam prefs set <chave> <valor> --scope project   # só este projeto
  devteam prefs set <chave> <valor> --scope global    # todos os projetos desta máquina
  devteam prefs list                                  # cada chave, seu valor e a camada de onde veio
  ```

  ou pelo app desktop: clique no nome do projeto para abrir as configurações dele. Se o projeto ainda tinha um `.dev-team-agents/user-data/preferences.json` da v2, o `devteam bind` o importou para a camada do projeto e moveu o arquivo para a quarentena do store.
- **Uma instalação v2 ainda não vinculada** — edite `.dev-team-agents/user-data/preferences.json` diretamente.

Os trechos JSON abaixo mostram cada chave e seu valor; aplique-os da forma que servir à sua instalação.

---

## Atualizações Automáticas (opt-in)

Habilite atualizações automáticas para que a verificação diária aplique novas versões em vez de apenas notificar:

```bash
.dev-team-agents/scripts/update.sh --enable-auto
```

Desabilite a qualquer momento:

```bash
.dev-team-agents/scripts/update.sh --disable-auto
```

Você também pode definir a preferência `auto_update` (veja [Onde ficam as preferências](#onde-ficam-as-preferências)):

```json
{ "auto_update": true }
```

A atualização automática vale apenas para esta instalação vendorizada (v2). Um projeto vinculado pela CLI `devteam`, aquele que tem `.dev-team-agents/project.json`, nunca é atualizado por um hook: a verificação diária notifica, e você executa `devteam update`. `install.sh` e `update.sh` se recusam a rodar em um projeto vinculado.

A verificação de atualização executa uma vez por dia. O intervalo é configurável:

```json
{ "update_check_interval_hours": 24 }
```

---

## Preferência de Idioma

Durante a instalação, o instalador pergunta em qual idioma os agentes devem conversar com você. Planos apresentados para aprovação e todas as respostas diretas usam o idioma configurado. Documentos (ADRs, changelogs, comentários de código) permanecem sempre em inglês.

Atualize a qualquer momento pela preferência `language` (veja [Onde ficam as preferências](#onde-ficam-as-preferências)):

```json
{ "language": "pt-BR" }
```

Valores comuns: `en` · `pt-BR` · `es` · `fr` · `de` · `ja` · `zh-CN`

---

## Sistema de Notificações

Agentes e hooks emitem notificações no formato DEV TEAM AGENTS ao longo das suas sessões:

- **ℹ️ info** — dicas rotativas e boas práticas (uma por sessão)
- **⚠️ warning** — janela de contexto se aproximando do limite, docs desatualizados, config ausente
- **🚨 critical** — janela de contexto no limite, instalação quebrada

Configure estas preferências (veja [Onde ficam as preferências](#onde-ficam-as-preferências)):

```json
{
  "context_window_percent_warning": 55,
  "context_window_percent_limit": 65,
  "suppress_notifications": false,
  "model_max_tokens": 0
}
```

| Chave | Padrão | Propósito |
|-------|--------|-----------|
| `context_window_percent_warning` | `55` | % a partir da qual um warning é emitido |
| `context_window_percent_limit` | `65` | % a partir da qual um alerta crítico é emitido |
| `suppress_notifications` | `false` | `false` / `true` / `["info"]` |
| `model_max_tokens` | `0` | Janela de contexto usada no percentual. `0` = auto (a janela do modelo em uso); um número fixa o valor |

Defina `suppress_notifications` como `true` para silenciar todas as notificações, ou como `["info"]` para suprimir apenas as dicas.

Os warnings de janela de contexto lêem a contagem de tokens de cache/input da última entrada de uso do transcript (do payload do hook Stop) — o tamanho exato do contexto enviado na última chamada à API, sem necessidade de multiplicador. A chave aposentada `transcript_multiplier` não faz mais parte do schema; se ainda estiver num `preferences.json` antigo, é ignorada. Defina `model_max_tokens` para corresponder à janela de contexto real do seu modelo caso troque por um modelo não-200k.

### Worktree e isolamento Docker

Controle como os agentes de codificação isolam o trabalho com estas preferências (veja [Onde ficam as preferências](#onde-ficam-as-preferências)):

```json
{
  "worktree_active": false,
  "worktree_base_branch": null,
  "worktree_commit_action": "ask",
  "worktree_path": ".worktrees",
  "worktree_docker_isolate": true
}
```

| Chave | Padrão | Propósito |
|-------|--------|-----------|
| `worktree_active` | `false` | Quando `true`, os agentes criam uma worktree por task **sem perguntar** |
| `worktree_base_branch` | `null` | Base branch para novas worktrees (`null` = auto-detectar a branch padrão do repo) |
| `worktree_commit_action` | `"ask"` | O que `/devteam:commit` faz em uma worktree ativa: `ask`, `finalize`, `rebase` ou `commit-only` |
| `worktree_path` | `".worktrees"` | Onde as worktrees são criadas (`<path>/<contexto>/<título>`) |
| `worktree_docker_isolate` | `true` | Com `worktree_active` e um projeto Docker Compose, sobe um stack isolado por worktree (containers/volumes/redes namespaceados, portas não publicadas) |

O arquivo de sessão `.dev-team-agents/.worktree-session` sobrepõe esses defaults para uma única task. No merge, os agentes fazem rebase na base branch, mergeiam e derrubam somente a worktree e seu stack Docker isolado. As quatro chaves são preenchidas automaticamente com esses defaults a cada sessão, se estiverem ausentes.

---

## Versionamento

Este repositório usa versionamento semântico via git tags (`v1.0.0`, `v1.1.0`, `v2.0.0`).

- Atualizações são lançadas como tags — sem auto-update a cada commit
- Um hook verifica novas versões uma vez por dia via GitHub API (configurado automaticamente pelo `install.sh`)
- Por padrão o sistema apenas notifica — execute `update.sh` para aplicar, ou habilite auto-updates conforme acima

**Política de bump de versão:**
- Mudanças quebradoras (alterações de comportamento de agente, skills removidas) → major
- Novos agentes ou skills → minor
- Correções e clarificações → patch

---

## Entrando na Sua Conta

Uma conta é necessária para usar dev-team-agents. Após a instalação, entre uma vez por máquina:

```bash
devteam auth login
```

Você será perguntado qual método quer usar para entrar:

| Método | Detalhes |
|--------|----------|
| **Email (sem senha)** | Receba um código de 8 dígitos por email; digite-o para entrar. Nenhuma senha para lembrar. |
| **Email + senha** | Crie uma conta: email e senha (10–64 caracteres). |
| **Google OAuth** | Entre com sua conta Google. Abre seu navegador de sistema com segurança PKCE. |
| **GitHub OAuth** | Entre com sua conta GitHub. Abre seu navegador de sistema com segurança PKCE. |

Seu token de atualização é armazenado no Keychain no macOS e com DPAPI no Windows; no Linux é um arquivo 0600, informado como inseguro por `devteam auth status`. O token de acesso nunca é persistido. Depois de entrar, você pode trabalhar **offline por até 7 dias** sem uma conexão de rede. Uma verificação online é necessária depois disso para atualizar sua licença.

**Nesta versão**, a exigência da conta é anunciada mas não é obrigatória — você verá um banner lembrando, mas os comandos rodam mesmo assim. **A próxima versão minor vai obrigá-lo**, bloqueando comandos gated até que você entre.

### Gerenciar sua conta

- **Sair** (revogar a sessão): `devteam auth logout`
- **Verificar status** (online e offline): `devteam auth status` ou `devteam auth status --offline`
- **Ver perfil** (email, nome de exibição, identidades vinculadas): `devteam auth profile show`
- **Atualizar nome de exibição**: `devteam auth profile update --name "Seu Nome"`
- **Mudar senha**: `devteam auth password change`
- **Redefinir senha**: `devteam auth password reset --email <endereço>`
- **Vincular um método de entrada** (Google/GitHub a uma conta existente): `devteam auth profile link`
- **Deletar conta** (irreversível): `devteam auth delete`

Veja [`PRIVACY.md`](../PRIVACY.md) para saber que dados coletamos e [`TERMS.md`](../TERMS.md) para os termos de uso.

---

## Layout de Diretórios Após Instalação

```
.claude/
├── dev-team-agents/        ← extraído do tarball (sem .git — seguro para commit)
├── user-data/              ← estado e configuração do usuário (preservado nas atualizações)
│   ├── preferences.json        ← idioma, thresholds, configurações de notificação (gitignored; importado para o store pelo `devteam bind`)
│   ├── graphify.json           ← deixado pelo plugin Graphify, que foi removido — mantido, nada o lê (ADR-0075)
│   ├── session-summary.md      ← gitignored
│   └── state.json              ← markers de estado consolidados (installed_version, last_update_check, etc.) — gitignored
├── agents/
│   └── dev-team/           ← symlink → .dev-team-agents/agents/
├── skills/
│   ├── project-context/    ← symlink → diretório da skill
│   └── ...                 ← um symlink por skill
├── commands/
│   └── devteam/            ← symlink → commands/ (invoque como /devteam:plan etc.)
└── settings.json           ← dispatchers de hook configurados automaticamente
```

## Commitando a Instalação

Como o `install.sh` baixa um tarball (não faz git clone), `.dev-team-agents/` não tem pasta `.git` aninhada. **Commite diretamente** para que todo o time receba os agentes no `git pull`:

```bash
git add .dev-team-agents/ .claude/agents/ .claude/skills/ .claude/commands/ .claude/settings.json
git commit -m "chore: add dev-team-agents"
```

Se preferir que cada desenvolvedor instale localmente:

```gitignore
# Opcional: ignorar a instalação (cada desenvolvedor instala localmente)
.dev-team-agents/
.claude/agents/dev-team/
.claude/skills/
.claude/commands/devteam/
.dev-team-agents/.worktree-session
```

### Windows: symlinks em uma instalação commitada

`.claude/agents/dev-team`, `.claude/commands/devteam` e cada `.claude/skills/<nome>` são **symlinks** (modo git `120000`). Quando alguém do time no Windows clona ou faz checkout de um repo que os commitou, o git só cria symlinks reais se houver suporte nativo — **Modo Desenvolvedor ligado, processo elevado ou `core.symlinks=true`**. Caso contrário, o git/MSYS escreve o caminho de destino de cada link em um arquivo de texto comum de ~62 bytes.

Essa falha passa fácil despercebida: o `ls -la` do `git-bash` ainda mostra os links falsos como `lrwxrwxrwx` (emulação do MSYS), mas o Windows e o Claude Code enxergam arquivos comuns — então todo o dev-team falha silenciosamente ao carregar (`/devteam:*`, agentes e skills somem). Confirme o estado real com `test -L` em vez de `ls`:

```bash
test -L .claude/commands/devteam && echo "link" || echo "quebrado"
```

Repare com o helper incluído, que corrige automaticamente quando o SO permite e, caso contrário, imprime as três opções de remediação (Modo Desenvolvedor, terminal elevado ou rodar o Claude Code como administrador):

```bash
bash .dev-team-agents/scripts/fix-symlinks.sh
```

Reinicie o Claude Code após o reparo para que ele reindexe comandos, agentes e skills. Ligar o Modo Desenvolvedor é a correção duradoura — ela também cobre clones futuros deste e de outros repos, sem nenhum passo de administrador.

**Um reparo ainda pode ser desfeito pelo seu próximo `git checkout`.** O `fix-symlinks.sh` corrige a *working tree* com `ln -s`, mas se o link foi commitado pela primeira vez com os symlinks bloqueados, o blob commitado é ele mesmo um arquivo comum (modo git `100644` em vez de `120000`) — sem relação com o reparo local. Todo checkout, pull, stash ou reset posterior, e todo clone novo de um colega, restaura esse blob quebrado. O script detecta isso e imprime `[DEVTEAM:SYMLINK_COMMIT_NEEDED]` com os comandos exatos — rode-os para tornar o reparo permanente:

```bash
git add .claude/agents/dev-team .claude/commands/devteam .claude/skills/<nome>
git commit -m "fix: restore dev-team-agents symlinks (were committed as plain files)"
```

De dentro do Claude Code você pode rodar o mesmo reparo como comando — `/devteam:symlinks` — que detecta o SO, executa o helper e guia você pela correção do SO quando os symlinks nativos estão bloqueados. Se os links estiverem quebrados a ponto de os comandos `/devteam:` não carregarem, rode o script `fix-symlinks.sh` diretamente como mostrado acima.
---

## v3 — Uma instalação por máquina (prévia)

Tudo acima descreve a **instalação v2 por projeto**, que continua funcionando e é o que o `install.sh` ainda faz. A v3 substitui isso por uma única instalação por máquina à qual cada projeto se vincula, então uma atualização é aplicada uma vez em vez de uma vez por projeto.

| v2 (este guia) | v3 |
|----------------|----|
| Framework copiado dentro de cada projeto | Um store versionado por máquina, projetos guardam dois links para ele (`scripts/`, `templates/`) |
| `bash .dev-team-agents/scripts/update.sh` por projeto | `devteam update` uma vez, depois `devteam sync --all` |
| Todos os projetos andam juntos | Pin e rollback de versão por projeto |
| Arquivos do framework commitados no repo do produto | Só o `.dev-team-agents/project.json` é commitado |

O marco M1 — store, bind, pin e migração do v2 — está implementado. O CLI tem instaladores próprios (ADR-0028): `scripts/install-cli.sh` no macOS e no Linux, e `devteam-setup-<versão>-<arch>.exe` no Windows, que traz o próprio Python — veja a seção *Instalação global* do README. O tap do Homebrew e o pacote winget ainda serão publicados. Um projeto v2 existente converte com `devteam migrate` (que previsualiza antes, e move a árvore vendorizada para quarentena em vez de apagar).

> Layout do store, modos de bind, registro de hooks, contrato `--json` e códigos de saída: [../CLAUDE-md/cli.md](../CLAUDE-md/cli.md)
