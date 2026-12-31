# Dev Team Agents

🇧🇷 [Veja a versão em Português do Brasil](README.pt-BR.md)

**Multi-agent development harness** — a harness for organizing AI agents in software development. Stack-agnostic, project-aware, and collaboratively maintained.

---

## What This Is

Not just a bundle of agents: it is the layer that governs how those agents plan, execute, test, review, and record their work.

Each agent has a defined role, expertise, and workflow integration. What makes it a harness rather than a collection is everything around them — the plan gate that blocks silent execution, the lifecycle hooks that enforce session memory, the review routing, the validators that keep the whole tree honest. They coexist with your project's own rules — project conventions always win.

18 agents cover the full development lifecycle: discovery, design, implementation, quality gates, and documentation. → See the full [Agent Reference](docs/agents.md).

---

## Quick Start — First result in under 10 minutes

### Desktop app (macOS / Windows)

1. Download the app from the [releases page](https://github.com/Dev-Toolbelt/dev-team-agents/releases) and open it — it installs the CLI for you
2. Sign in
3. The app checks git, Python and your AI provider (Claude Code, Codex or opencode), and offers to fix what it can
4. Choose a project folder, confirm what was detected, and start your first task

The first task only reads your code: audit a module, or review your latest changes, in the provider's read-only mode.

In a project's settings, integrations open from cards in a grid. The Git tab can clean up merged branches and stale worktrees, but it first shows a preview of what will be deleted and removes nothing until you confirm. The Docker tab shows which compose files the project uses and lets you change them; a mapping, for example to files in `infra/`, takes precedence over a compose file at the project root. While Up or Down runs, Compose's output appears below the stack.

**New project > Static site** starts a client site from one screen: pick the folder, the GitHub repository, the client's briefing files and logo references, and whether the site uses NuviCMS. The app sets the project up, configures dev-team-agents in it (the routing section and rule blocks in CLAUDE.md / AGENTS.md, so a later health check finds nothing missing), creates the repository and runs the briefing, the SEO guide, the content map, the logo kit (the icon kit: app icons, favicons and web manifest), the design system, the social share image and three high-fidelity layout proposals, showing each step as it goes. It then stops for the client's choice of direction; once you record it, the run builds the prototype of that direction, every page, and the implementation plan, whose first sprint sets up the Astro project (ADR-0086). Each document the run writes is committed, in public repositories too and with no review stop, so the sprints start from committed history. The client briefing is committed as well, so in a public repository it becomes public. A new static-site project uses the `site` docs layout (ADR-0122): brand material in `brand/`, the layout proposals and prototype in `design/`, and the logo kit in `brand/logo-kit/`. Existing projects keep their folders. Every machine that works on a `site` project must update to the current CLI and installed core, because an older CLI rejects the layout.

**Tools** (the button beside **New project**) runs the Logo Kit, the SEO guide and the Design system on their own, without a new project. Pick a tool and a destination: a new folder on this computer, where you save the results as a `.zip` or to a folder of your choice, or a project already bound here, where the files are written but not committed. Before a tool runs, the app asks the tool's questions: a numbered list with one field per question and the recommendation one click away. It checks again with your answers, up to three rounds, then runs with them. A check that fails offers **Check again**; at the third round **Run anyway** runs with the recommendations. **Download log** saves a run's or a check's log as a text file, with home folders and secrets redacted; it can still hold client data. The check writes nothing in a project.

**Runs** keep going in the background. A tool run or a Static site run can be minimized with **Minimize** while it continues, and several runs can go at once, including two of the same tool; a repeated label gets a " (2)" suffix. The status bar's **Runs** segment (`Cmd+J` on macOS, `Ctrl+J` elsewhere) opens a panel at the bottom right with the live runs. The **Runs** section at the foot of the sidebar lists them too. A run for a project that is already busy joins that project's queue and starts by itself when the project is free; the queue is cleared when the app quits. The **Runs** section lists the runs in progress and a history of every run on this computer, including runs started from the CLI, marked "via CLI". A project's **Library** section, in the sidebar's **Project** group, is always listed. It shows the files its tool and Static site runs produced.

### Integrated updates

The desktop app coordinates updates for the App, CLI, and shared core. In **Settings**, explicitly
enable automatic updates for this computer; this setting is separate from a project's `auto_update`
preference. Checks are read-only until you choose **Update now** (or enable the opt-in), and the app
shows measured download progress before restarting automatically.

Managed channels are Homebrew, the standard per-user `~/.local` install on macOS, and the per-user
Windows x64 installer. A custom CLI path is never replaced automatically. The order is CLI, then
`devteam update` for the shared core (including unpinned-provider sync; pins remain), then the
prepared App handoff. The existing `devteam update` command updates the core store; it does not
replace the CLI executable.

Automatic updates require a signed release. The App must carry the build-time Ed25519 public trust
key, the CLI manifest and payload must verify, macOS artifacts must be Developer ID signed and
notarized, and Windows installers must have the configured Authenticode publisher. Development,
unsigned, or missing-key builds fail closed and ask for a manual release. This repository does not
claim a production signed-release run until those CI credentials and artifacts exist.

Updates use the reusable `AppDialog` modal inside the App, with its logo, shared colors, and
appearance. Other dialogs will adopt this shared component gradually. Background
checks stay quiet when only development, unsigned, or missing-trust restrictions prevent updating.
An explicit check explains those restrictions in the modal; diagnostic codes stay in expandable
technical details. Closing the modal leaves active updates running, and real failures remain visible.

### App language

Open **Settings** from the navigation menu, next to Catalog and Global Skills. The screen needs no project. Its **App** group holds **App language**, which is saved as soon as you choose it:

- **Auto** (default): follows the operating system's language. A computer set to Portuguese uses Português (Brasil); any other language uses English.
- **English**
- **Português (Brasil)**

The setting applies to this computer's operating system user account. It covers every screen, the native menus, the tray, the About window, the app dialogs and the system notifications the app can translate. A text without a translation appears in English. Content the command-line tool supplies, such as catalog entries, CLI messages, errors and hints, is shown as received. So are notifications the app cannot translate, which may appear in the agents' language.

App language is separate from **Conversation language**, the `language` preference that sets the language the agents reply in. Changing one does not change the other.

Dates and numbers follow the operating system's regional format. Money is always shown in US dollars.

### Auto Pilot

Open **Settings** before starting a long Auto Pilot run. The **Auto Pilot** section has a temporary **Keep this computer awake** switch. It uses the desktop app's in-memory Electron request and starts off after every app restart. It stays active when a window is hidden to the tray and is released when you switch it off or the app quits.

The switch does not change macOS or Windows power plans and does not run `pmset`, `powercfg`, `sudo`, or an administrator command. Keep the computer connected to power. Closing a laptop lid, forced hibernation, shutdown, restart, or a critical battery condition can still stop the run. The desktop app must remain open.

The provider tabs show the preparation required for each tool and copy only the command below. Copying does not start a provider or an Auto Pilot run.

| Provider | Command | Before you leave |
|---|---|---|
| OpenAI Codex | `$devteam-autopilot start` | In `/hooks`, review and enable only the devteam hooks. Set `approval_policy = "never"` and keep sandbox access limited to the approved worktree and commands. |
| Claude Code | `/devteam:autopilot start` | Use `acceptEdits` or `auto` permission mode and allow only commands required by the approved plan. |
| OpenCode | `/devteam:autopilot start` | Allow edits and the approved plan's commands using the permission syntax of the installed version. The dev-team plugin must be able to re-prompt a stopped turn. |

The app never writes provider configuration, changes provider permissions, or starts the run for you. Use `Run attended` when the required provider setup is not ready.

In Codex Desktop, use this retry only when starting an approved local-only run.
If the selection arrives separately or the start returns `not_armed`, send
`$devteam-autopilot start` as a new message in the same conversation.
If the error includes `details.unrouted`, follow the `devteam sync` hint first.
For a paused run, use `$devteam-autopilot resume` instead.
Wait for a run ID before leaving. If no ID appears, check hook trust in `/hooks`.

### CLI only

```bash
brew install dev-toolbelt/devteam/devteam    # macOS, once the first release is published
winget install DevToolbelt.Devteam           # Windows, once the first release is published
bash scripts/install-cli.sh --from .         # today: from a clone
devteam start                                # inside your project
```

Start with five commands — `plan`, `fix`, `review`, `commit`, `pr`. The rest appear as you use them.

## Prerequisites

**Python 3** must be installed on your system — it powers the render engine and safe JSON merges into `settings.json`. Nothing else is required beyond your CLI of choice.

If it's missing, the installer, updater, and `/devteam:health-check` will warn you and continue in degraded mode. Install it with:

| OS | Command |
|----|---------|
| macOS | `brew install python3` |
| Linux (Debian/Ubuntu) | `sudo apt install python3` |
| Linux (Fedora/RHEL) | `sudo dnf install python3` |
| Windows | [python.org/downloads](https://www.python.org/downloads/) or `winget install Python.Python.3` — under Git Bash, `python3`, `python` or the `py` launcher all work: the scripts use whichever is Python 3.9+ (the Microsoft Store stub is skipped) |

### Helper tools, installed for you

The CLI installer and every `devteam bind` install the tools the agents rely on, without asking, and list each one as it goes: `rg`, `fd`, `jq`, `ast-grep`, `tokei`, `delta` (search and diff review with fewer tokens), `codegraph` (code graph served to agents over MCP), `gitleaks` (secret scanning) and `semgrep` (static security analysis). Each download is pinned and checked against its sha256, nothing needs `sudo`, and a tool that cannot be installed is reported and skipped without stopping the install. `devteam tools list` shows what you have, `devteam tools install` retries, and `DEVTEAM_SKIP_TOOLS=1` turns it off (CI images, managed machines). semgrep needs Python 3.10+ and has no native Windows build.

With `gitleaks` installed, a `git commit` an agent runs is scanned first and refused when it carries something that looks like a secret. A false positive is marked with a `gitleaks:allow` comment on the line or its fingerprint in `.gitleaksignore`.

---

## Quick Install

| CLI | One command | Docs |
|-----|-------------|------|
| **Claude Code** | `curl -sSL https://raw.githubusercontent.com/Dev-Toolbelt/dev-team-agents/main/scripts/install.sh \| bash` | [docs/install-claude.md](docs/install-claude.md) |
| **opencode** | `bash <(curl -sSL .../scripts/install-provider.sh) opencode` | [docs/install-opencode.md](docs/install-opencode.md) |
| **Codex CLI** | `bash <(curl -sSL .../scripts/install-provider.sh) codex` | [docs/install-codex.md](docs/install-codex.md) |

Run the command from your **project root**. The Claude installer asks for your preferred conversation language. opencode and Codex CLI are **not bundled** in the Claude slim install — they bootstrap on demand via `install-provider.sh`.

opencode needs **1.18.29 or later** on the 1.x line, or **2.3.0 or later** on the 2.x line. The plugin runs on both. See [supported opencode versions](docs/providers.md#opencode-versions).

> Full model-tier map, known limitations, and adding a new provider: [docs/providers.md](docs/providers.md)

Each tier carries an ordered model priority list, resolved to the first model your provider reports as available on this machine (with fail-open to the primary entry when nothing matches).

After Claude install, start the setup flow by typing:

```
Help me set up this project with dev-team-agents
```

> **Advanced Claude options** — specific version, update, version pinning, auto-update, notifications, and directory layout: [docs/installation.md](docs/installation.md)

---

## Signing In

An account with dev-team-agents is required to use the framework ([ADR-0029](docs/development/adrs/0029-mandatory-accounts-owned-by-the-cli-licensed-through-a-signed-offline-entitlement.md)). 

**In this release**, the account requirement is announced but not enforced — you can run without signing in, though a banner will remind you. **The next minor release will enforce the requirement** and block gated commands until you sign in.

### Sign in once per machine

After installation, sign in with:

```bash
devteam auth login
```

You'll be prompted to choose a sign-in method:

| Method | How it works |
|--------|-------------|
| Email (passwordless) | Receive an 8-digit code by email, type it to sign in. No password to remember. |
| Email + password | Create an account with email and password (10–64 characters). |
| Google OAuth | Sign in with your Google account; opens your system browser. |
| GitHub OAuth | Sign in with your GitHub account; opens your system browser. |

The refresh token is stored on your machine: in the Keychain on macOS, with DPAPI on Windows, and on Linux in a 0600 file, which `devteam auth status` reports as insecure because no OS keychain is available there. You can revoke it at any time with `devteam auth logout`.

### What works offline

After signing in, dev-team-agents works **offline for up to 7 days**. After that, an online check is required to refresh your license and continue. This ensures you have time to work uninterrupted even if you're away from the network.

### Learn more

- **Privacy Policy**: [PRIVACY.md](PRIVACY.md) — what data we collect and how we protect it
- **Terms of Use**: [TERMS.md](TERMS.md) — account requirements, trial, and licensing

---

## Global Install (v3 preview)

`devteam` installs the framework **once per machine** and binds each project to it, so an update is applied once instead of once per project. Milestone M1 — store, bind, version pinning and v2 migration — works today. The CLI installs with its dependencies ([ADR-0028](docs/development/adrs/0028-the-devteam-cli-installs-with-its-dependencies-on-windows-and-macos.md)), from the first release that contains it:

| Platform | Install the CLI | Dependencies |
|----------|-----------------|--------------|
| macOS / Linux | `curl -fsSL https://raw.githubusercontent.com/Dev-Toolbelt/dev-team-agents/main/scripts/install-cli.sh \| bash` — or `bash scripts/install-cli.sh --from .` in a clone | Python 3.9+ and git; on macOS the script starts the Command Line Tools installer when they are missing |
| Windows | `devteam-setup-<version>-<arch>.exe` from the [releases](https://github.com/Dev-Toolbelt/dev-team-agents/releases), or **Install the CLI** in the desktop app | None: the installer carries its own Python and offers to install Git for Windows |

Both install for your user only, put `devteam` on your PATH and install the framework into the store. When the framework the installer brings is newer than the active one, the installer makes it active and runs `devteam sync --all`. It never moves the active framework back to an older version. The Homebrew tap and the winget package are still to be published.

| Step | Command |
|------|---------|
| Bind a project | `devteam bind /path/to/project` |
| List what's available | `devteam catalog agents|skills|commands` |
| Manage your global Claude / Codex / opencode skills | `devteam skills list\|show\|install\|remove` |
| Connect GitHub, Jira and Cloudflare accounts | `devteam integration connect github\|jira\|cloudflare`, test, disconnect, config |
| See every agent task across bound projects (the app's Board reads the same) | `devteam tasks list\|watch` |
| See one session's agent tree with duration, model, tokens, estimated list-price cost, bounded prompt excerpts and available review detail | `devteam tasks trace <session>` |
| Search a project's sessions, turns and agent tree as one graph, including tokens, estimated list-price cost and explicit review dispositions when recorded (the app's Canvas reads the same) | `devteam tasks graph --project <id>` |
| See which sprint tasks are ready, blocked or claimed, and the waves their dependencies imply | `devteam backlog ready` |
| Check a sprint file's dependency graph (cycles, unknown ids, out-of-order waves) | `devteam backlog lint` |
| Inspect dependencies and concurrency conflicts between sprints, including external prerequisites | `devteam backlog graph [<scope>] --json` |
| Show the screens, states, pinned prototype links and open design gaps of one sprint task (gated layout) | `devteam design slice TASK-NNN` |
| See cost and reliability per agent and command, or a project's dashboard aggregates; pair `--trend-from YYYY-MM-DD` and `--trend-to YYYY-MM-DD` for an inclusive UTC chart period | `devteam insights report` · `devteam insights report --project <id>` |
| Read how this checkout's local environment starts and stops (the catalog in `project.json`), show the commands it would run and why it would ask, and request or forget remembered approvals | `devteam environment show` · `devteam environment record` · `devteam environment request` · `devteam environment forget` |
| See which Docker stacks belong to which checkout, start or take down one stack (a worktree's included), stop this checkout's stacks, remove orphaned worktree stacks (preview first), and remove an isolated worktree stack's volumes | `devteam docker status` · `devteam docker up` (previews; add `--apply` to start, and `--stream` to see Compose's output as it runs) · `devteam docker down` (`--stream` likewise; `--if-idle` refuses a stack in use; `--volumes --expect <digest>` with the digest from `devteam docker status --volumes`) · `devteam docker stop` · `devteam docker clean --orphans` (previews; add `--apply` to remove; `/devteam:down orphans` runs the same preview) |
| List the local processes left in worktrees and stop the chosen ones (SIGTERM only; not checked on Windows) | `devteam process list` · `devteam process stop --process <pid>:<id>` |
| List the temporary folders sessions left behind and clean the chosen ones (Claude Code sessions only; not checked on Windows) | `devteam temp list` · `devteam temp clean --apply --folder <id>:<path>` |
| Read a checkout's worktrees, branches, pull requests, staged and unstaged changes, and commit log (read-only) | `devteam git worktrees` · `devteam git status` · `devteam git branches` · `devteam git log` · `devteam git prs` (each takes `--path`; add `--json` for the app's contract) |
| Start, resume, stop and review an autopilot run, and read its morning report and decisions log (`--json` for the app's contract) | `devteam autopilot` (`start`, `resume`, `status`, `report`, `list`, `show`, `resolve`; the rest are for the agent and hooks) |
| Inspect a dependency-driven sprint orchestration and its fork, run, review and integration evidence | `devteam sprint-run status <id> --json` |
| Create a client site project and run its steps unattended: repository, briefing, SEO guide, content map, logo kit, design system, social share image, layouts, the client's approval, prototype, implementation plan (the app's **New project** does the same) | `devteam workflow run static-site [--option cms=nuvicms]`, then `devteam workflow answer approval --choice <id>` and `run --resume` (`list`, `preflight`, `status`, `artifact`, `export`) |
| Compare the branch diff with the base branch's ADRs and reuse rules before a PR (`--base <ref>`, `--json`) | `devteam check` |
| List candidate rules from past corrections and resolved PR review threads (nothing is written) | `devteam mine sessions` · `devteam mine reviews` |
| Ask a tool's pre-run questions without running it (the check writes nothing in a project), then run it with the answers from a file | `devteam workflow clarify <tool> --standalone --provider p` · `devteam workflow run <tool> --standalone --provider p --answers-file <json>` |
| Update every bound project at once (it then removes the core versions nothing uses, keeping the previous one for a rollback; `--no-gc` keeps them all). A project a workflow is running in is skipped and reported | `devteam update` |
| Hold one project on a version | `devteam pin 3.0.0` |
| Convert an existing v2 install, either shape (`bind` refuses one; the app's bind dialog offers it) | `devteam migrate --apply --untrack`, then commit |
| Move a project's memory into the store | `devteam upgrade --apply` |
| Manage credentials (set, get, audit, migrate v2) | `devteam cred set|get|list|unset|import|check|backends` |

Running from a clone on Windows instead, call the CLI as `py -3 scripts\cli\devteam …` — the extensionless file's shebang does not execute there. A bound project keeps a committed `.dev-team-agents/project.json` (its identity and knowledge folders) and two links into the store (`scripts/`, `templates/`); no copy of the framework, and no framework diffs in your product repository.

`devteam bind` defaults to `--mode=auto`, which resolves to **`link`** (symlinks into the store, or NTFS junctions on Windows without Developer Mode) on any filesystem that supports either — the recommended mode, since a later `devteam update` reaches every project bound this way with no further step. `copy` (the fallback for a filesystem with neither symlinks nor junctions) and the opt-in `vendored` mode also pick up each update: `devteam update` syncs every bound project, and a pinned project stays on its pinned version. Run `devteam sync` for one project by hand only when the update skipped it or its sync failed; `devteam update` reports both. When a Codex sandbox on Windows cannot read the devteam core through the link, run `devteam store access --repair`; choose `copy` if that does not help (ADR-0137). If a link disappears — a `git rebase` onto a commit that still had a vendored `.dev-team-agents/scripts` removes it — the next hook re-binds the project by itself through the `.dev-team-agents/core-dir` pointer, on Claude Code, Codex and opencode alike.

Skill paths such as `.dev-team-agents/skills/<category>/<name>/SKILL.md` resolve in a bound project only after it runs `devteam sync` once on this release. A project bound before then has no skills folder under `.dev-team-agents/` until that sync. `devteam doctor` reports any skill path that still does not resolve.

A `link` bind for Claude Code also gives Claude read access to the store's `core/versions` directory, where the linked skills live, together with an `Edit` deny rule on the same directory. Both go into the project's `.claude/settings.local.json`; your own entries are kept, `devteam unbind` removes what the bind added, and nothing is granted if the deny rule cannot be written or if git tracks that file. opencode and Codex get no such entry. **The deny rule is not a sandbox.** It stops Claude's file tools and the shell writes Claude Code recognises, but an interpreter command you allow, such as `python3 -c "open(path, 'w')"`, can still write into that directory, which every link-bound project loads.

Clients behind the store's declared schemas can still use `devteam backlog status` (read-only) and
`devteam sprint-run manifest --base <branch>` (writes only machine-local consent state; grants no execution).

> Store layout, bind modes, hook wiring, the `--json` contract and exit codes: [CLAUDE-md/cli.md](CLAUDE-md/cli.md)

### Integrations — GitHub, Jira and Cloudflare

Connect your GitHub, Jira and Cloudflare accounts once; every project on your machine can then use them. Tokens are stored securely in the OS keychain and never displayed again. Project-specific bindings (which repository, which Jira project, which Cloudflare zone) are committed to each project so your team stays in sync.

**Create tokens:**
- **GitHub**: [Personal access tokens (fine-grained)](https://github.com/settings/personal-access-tokens/new) — select **Repository access: Public repositories (read-only)** and permissions **Metadata (read-only)**, or for private repos grant **Contents (read-only)** + **Metadata (read-only)**.
- **Jira Cloud**: API tokens at [id.atlassian.com](https://id.atlassian.com/manage-profile/security/api-tokens). You'll also need your email address. For self-hosted Jira Data Center, use a Personal Access Token (PAT) instead.
- **Cloudflare**: a scoped [API token](https://dash.cloudflare.com/profile/api-tokens) with only the permissions your agents need (e.g. **Zone: DNS: Edit**, **Zone: Cache Purge: Purge**). Never the Global API Key.

Connect them with:
```bash
devteam integration connect github
devteam integration connect jira --field site_url=https://acme.atlassian.net --field email=me@example.com
devteam integration connect cloudflare --field account_id=<account-id>
```

Each prompt reads the token from stdin only — never from the command line, which would leave it in your shell history. The token is sent only to the configured origin over HTTPS and stored in your machine's keychain.

Then, in each project, bind the integration to your repository or project:
```bash
devteam integration prepare github repository owner/repo-name --path /path/to/project
devteam integration config set jira project_key PROJ
devteam integration config set cloudflare zone_id <zone-id>
```

`integration prepare` requires read access to an existing GitHub repository. It initializes or prepares local Git, restores bind exclusions after a late initialization, fetches all remote branches, and checks out, tracks or fast-forwards a safe default when the histories are compatible. It is safe to retry and preserves non-overlapping local files. It never creates a GitHub repository, commits, pushes, creates a merge commit, rebases, or replaces an existing origin. If a conflict is found after initialization or fetch, that safe setup may remain for the next retry, but local files are not overwritten. Private-repository authentication is used only by the fetch process.

In the desktop app, open **Project → Integrations → GitHub**, then choose **Save** for the first setup or **Sync repository** to retry it. You can also use `devteam integration resources github repos`, `devteam integration resources jira projects` and `devteam integration resources cloudflare zones`.

**Agents can execute Cloudflare API calls** (DNS records, cache purge, WAF and cache rules, Pages rollbacks, Workers/R2/KV/D1 inspection) through `devteam integration call cloudflare <METHOD> <endpoint>` ([ADR-0031](docs/development/adrs/0031-agents-call-integration-apis-through-a-cli-proxy-that-holds-the-token.md)). The CLI makes the request with the stored token, so the token never reaches the agent, the chat or the environment. Reads run freely; every write (`POST`/`PUT`/`PATCH`/`DELETE`) needs `--allow-write`, which agents pass only after you confirm the exact change. On top of that, `devteam bind` writes each provider's own approval rule ([ADR-0032](docs/development/adrs/0032-bind-writes-provider-native-ask-rules-for-integration-writes.md)), so Claude Code, opencode and Codex prompt you themselves before any write runs — a prompt the agent cannot answer for you (Codex applies it once you trust the project; `devteam doctor` tells you). Endpoints whose response is a credential are refused outright, and every call is recorded in the credential audit log.

The desktop app also has a **Credentials** tab on each project screen for creating and editing `.dev-team-agents/credentials.local.json` as a free-form tree, with per-field secrets, a per-group production flag, search, group duplication and drag-and-drop ordering — or use `devteam cred local init`, `show`, and `patch` from the CLI. A secret entered there is stored in the machine's secret store (Keychain, DPAPI) and the file keeps only a reference; `devteam cred local secure --apply` moves existing plaintext secrets out of the file.

**Backlog trackers** (sprints, epics and tasks in GitHub Issues, and the protocol for other tools): [docs/tracker-protocol.md](docs/tracker-protocol.md).

---

## Getting Started

After installing, start the setup flow by telling your CLI:

```
"Help me set up this project with dev-team-agents"
```

The `setup-assistant` will:

1. **Detect** whether this is a first-time setup or a refresh — and adapt accordingly
2. **Scan** existing files (README, CLAUDE.md, package manifests, git history) and summarize what it found
3. **Ask** which type of project this is: new from scratch, inherited/unfinished, or maintenance on a live system
4. **Collect** configuration in a single exchange: tests required, CI/CD platform, cloud provider, issue tracker
5. **Present a plan** for your approval before creating or modifying anything
6. **Generate** living context docs in `docs/` (stack, architecture, code standards, backlog index) and append a compact `## dev-team-agents` routing section (under 50 lines, loaded every turn) to `CLAUDE.md` and, when Codex or opencode is installed, to `AGENTS.md` — the same text in both
7. **Confirm** what was configured and point you to the relevant workflow guide

The full setup typically takes 5–10 minutes. Re-running on an existing project triggers refresh mode — reads git history since the last run and patches only the affected docs.

---

## Usage Metrics

Curious how the agents and commands actually get used? See the latest anonymous usage report: [docs/reports/metrics-last-20-days.en.md](docs/reports/metrics-last-20-days.en.md).

---

## Slash Commands

After installation, Claude Code and opencode expose slash commands under the `/devteam:` namespace. In Codex, the project-local default is the generated skill path `$devteam-<name>`. Each entrypoint spawns the appropriate agents and scopes work to the current git branch or worktree. Finished work closes in one format: a title marked ✅, ⚠️ or ❌, then only the sections it needs (see [closing message](skills/shared/output-format/references/closing-message.md)).

Implementation commands also take a sprint task (`/devteam:backend TASK-003`): they read its spec and the scenarios it covers, write failing tests from those scenarios first when your project requires tests, implement only what they cover, and mark the task done after review. Specs are checked at the end of each session for broken IDs, dependencies and task links ([ADR-0037](docs/development/adrs/0037-spec-status-scenario-ids-and-a-mechanical-spec-lint-close-the-spec-driven-loop.md)).

**New systems get a gated documentation flow** ([ADR-0045](docs/development/adrs/0045-a-gated-pre-implementation-documentation-flow-is-the-default-docs-layout-for-new-projects.md)). `/devteam:setup` on a new project records `"docs_layout": "gated"` in `project.json` (a static-site project records `"site"` instead, and setup keeps any layout already recorded; ADR-0122) and creates the layout from `docs/process.md`: dated raw inputs in `docs/source/`, `prd.md`, `glossary.md` and `nfr.md`, the technical docs (`trd.md` index, `data-model.md`, `api-contracts.md`, `security/threat-model.md`, `adr/`), and for UI projects `design/tokens.json`, flows and per-state screenshots. `/devteam:plan` then walks the stages in order — raw inputs, product, technical and design in parallel once the PRD is approved, reconciliation, feature spec, plan — and stops at each gate for your approval. Each fact has one owning document, so schema lives only in `data-model.md` and endpoints only in `api-contracts.md`. Files in `docs/source/` and `docs/design/prototypes/` are never edited, which a hook enforces on every provider. A task whose contract has an open point, or a frontend task without approved screenshots, is reported Not Ready and refused. Projects already on `docs/development/` keep working unchanged; `/devteam:health-check` offers an opt-in migration. Each feature's flow pins one prototype version in its frontmatter, and a new import resets that feature's screenshots to draft until they are approved again. `design/screen-map.md` maps roles, navigation, journeys and design gaps across features. A frontend task lists the screens it builds in a `**Screens**:` field, and a task that touches a screen with an open design gap is Not Ready; agents read a task's design through `devteam design slice TASK-NNN` instead of whole flow files and every screenshot ([ADR-0117](docs/development/adrs/0117-gated-design-artifacts-have-one-pinned-prototype-version-per-feature-stable.md)).

| Command | What it does |
|---------|-------------|
| `/devteam:setup` | Onboarding — detects first run vs refresh, then setup-assistant configures `CLAUDE.md`, `docs/`, the wiki, and your preferences |
| `/devteam:plan` | Planning — product-analyst leads and produces a business-only requirements doc per scope plus a spec per feature; software-architect joins on explicit technical request or when a spec trips the contract gate. A plain-language planning request takes the same path |
| `/devteam:backend` | Backend implementation — backend-developer + database-specialist → backend-test-specialist |
| `/devteam:frontend` | Frontend implementation — frontend-developer + ui-ux-designer → frontend-test-specialist |
| `/devteam:mobile` | Mobile implementation — mobile-developer + ui-ux-designer (when relevant) |
| `/devteam:fullstack` | Full-stack implementation — backend + frontend teams in parallel; after you approve the plan it continues on autopilot (`--attended` opts out) |
| `/devteam:sprint` | Execute approved sprints from `/devteam:plan` — by default each sprint in its own worktree on `sprint/<scope>-<n>` with its own isolated infra when the project uses Docker, its tasks in order; a request for several sprints runs one session fork per sprint (under `sprint_execution_strategy=worktree`, several numbers or paths run in this session, independent ones (`Runs with`) in parallel, and `--all` only shows the `--orchestrate` command and the sprint selection); worktree per task remains an option for one sprint; the task's agent bound to its spec and looking in your documents before asking, each task reviewed, resumable; the dependency graph is linted, a task whose blocker is still open is held back, tasks are claimed so a second session on the same sprint is told instead of redoing work, and the active sprint is re-injected after a compaction; after you approve the plan it continues on autopilot (`--attended` opts out); `/devteam:sprint status` prints the progress of every sprint, what each open sprint depends on, and which sprints can run in parallel, in the project's `language` |
| `/devteam:orchestrate` | Runs the current session as the `orchestrator`: it routes each request to the right flow and agents, relays between them and you, and checks every result (spawn result, review marker) before it counts as done. Set `orchestrator_default` to make it the session default on Claude Code; on opencode pick it in the agent switcher, on Codex run `$devteam-orchestrate` per session |
| `/devteam:spec` | Retroactive spec — writes the spec of a feature that already exists from its code, tests and docs; qa-specialist checks every scenario against the running feature, existing tests get the scenario token, and you decide each divergence (describe it as built, or keep the intended behavior and fix it) |
| `/devteam:brief` | Client kickoff, business-only — strategic briefing from the client's briefing files, one or several (`pdf`, `docx`, `txt`, `md`) (product-analyst) |
| `/devteam:briefing` | Plan a project using the client's filled-in briefing form as the top reference |
| `/devteam:brand` | Visual identity — brand guide and design system from the client's logo (ui-ux-designer) |
| `/devteam:layout` | Three distinct high-fidelity layout proposals from a reference folder (briefing, references, logos) for client approval: real HTML, CSS and JS of each direction's home page on the design system's tokens, shown in desktop and mobile frames, saved locally, or published as a private Artifact on Claude Code with `--publish` (ui-ux-designer) |
| `/devteam:prototype` | The approved layout direction as a portable prototype of every page of the content map, with each copy tagged by its field id and port notes for the Astro project (frontend-developer) |
| `/devteam:content-map` | Every page, section and field of a client site, with stable field ids and where each value will live, from the briefing and the SEO guide (product-analyst) |
| `/devteam:site-plan` | Specs and sprints for a client site from its content map and approved prototype; the first sprint sets up the project and, with NuviCMS, installs and wires its SDK (software-architect + product-analyst) |
| `/devteam:logo-kit` | Faithful reconstruction of the client's existing logo from one reference, with a flat finish: vector master, layout and contrast variants and a color board, written to a committed `kit-logomarca/` directory (`brand/logo-kit/` in a `site` project). The icon kit in `icones/` holds the symbol, app icons, badges, favicons, the web app manifest and the head tags for the site; shown as a private Artifact on Claude Code unless `--local` is passed |
| `/devteam:og-image` | The client's default social share image, sized per the share-preview rules, with the headline and CTA line from the briefing, the logo master and the brand colours, written to `og-image/` beside the brand guide, with an editable SVG and `og-tags.html` (the image's Open Graph and Twitter tags); overwritten on every run, but uncommitted changes in that directory are never overwritten; shown as a private Artifact on Claude Code unless `--local` is passed (ui-ux-designer) |
| `/devteam:design-system` | One self-contained design system document from the client's logo and, optionally, a briefing; from a logo kit it also reads the kit's color board and is where its colors are written down (ui-ux-designer) |
| `/devteam:design` | UI/UX design — ui-ux-designer |
| `/devteam:relayout` | Redesign an existing screen to match visual references — ui-ux-designer + frontend-developer, mandatory reference/target-screen gate, isolated worktree, automatic post-execution review |
| `/devteam:seo` | SEO quality gate — seo-specialist (technical, on-page, Core Web Vitals, structured data, AI search (AEO/GEO)) |
| `/devteam:seo-guide` | SEO guide for a site not built yet, written from the client briefing: search intents and keyword hypotheses, site architecture, guidance per page, share (Open Graph) text tags, structured data, AI answers (AEO/GEO), measurement and open items (seo-specialist) |
| `/devteam:fix` | Bug fix — the bug is reproduced first; relevant developer(s) → test-specialist |
| `/devteam:refactor` | Refactoring — software-architect plans, then developer(s) execute |
| `/devteam:architect` | Architecture decisions and ADRs — software-architect; after you approve the plan it continues on autopilot (`--attended` opts out) |
| `/devteam:autopilot` | Run an approved plan while you are away: `start`, `resume`, `review`, `stop`. Questions are decided or parked in a log you review in the morning; nothing is merged into your base branch, deployed or published, and it pushes only when you chose that before leaving. Its next steps are offered as questions; the typed commands still work |
| `/devteam:review` | Code review — code-reviewer + software-architect + security-specialist + qa-specialist; on a PR/MR, drafts a comment for its owner — or approves it when nothing blocks — after you confirm. When you apply the findings, it re-reviews the fixes for up to 3 rounds and stops early when a round comes back clean or stops making progress |
| `/devteam:qa` | Quality assurance — qa-specialist; one result per scenario, and screens are checked in a browser with screenshots, and video when needed |
| `/devteam:release-qa` | End-to-end QA of every feature in a release (local, staging or production) — qa-specialist |
| `/devteam:audit` | Deep module/area analysis — backend-developer + frontend-developer + security-specialist + devops-specialist; saves report to `docs/audit/` |
| `/devteam:security` | Security audit — security-specialist + software-architect |
| `/devteam:dba` | Database work — database-specialist + software-architect |
| `/devteam:devops` | Infrastructure / CI/CD — devops-specialist |
| `/devteam:tester` | Tests only — backend-test-specialist + frontend-test-specialist |
| `/devteam:docs` | Documentation — technical-writer |
| `/devteam:pr` | Pull request — drafts title + description, asks for confirmation before creating; before the push, asks a CI/CD-aware quiz (watch Actions vs. push-only) when GitHub Actions is configured |
| `/devteam:push` | Push — asks a CI/CD-aware quiz (watch CI + auto-fix vs. push-only vs. other) when GitHub Actions is configured; pushes normally otherwise |
| `/devteam:merge` | Merge — detects a non-default working branch and asks the target; detects an isolated worktree/infra and offers commit + rebase + merge + teardown (recommended) vs. commit + merge only vs. merge only; nudges `/devteam:learn` if it hasn't run since the last commit |
| `/devteam:commit` | Commit — reads staged changes, silently captures session knowledge into docs, groups by layer, writes and runs commits |
| `/devteam:learn` | Knowledge capture — consolidates session decisions, patterns, and discoveries into docs, wiki, and ADRs, then auto-commits the result (declares the commit manifest in its plan). `--auto` skips the approval question and limits the pass to what the current session, branch or worktree touched |
| `/devteam:rule` | Standardization — catalogs a mandatory reuse rule (e.g. `/devteam:rule use o componente XPTO em todo o projeto`) into `docs/development/reuse-guidelines.md`, so future work never overlooks it. Classified as `code-pattern`, `path-convention`, `design-rule`, or `review-rule`, optionally limited to a path (`scope`) and graded `blocking` or `advisory`; enforced by the review gate and, for the mechanizable types, by a Stop-hook lint that covers uncommitted changes |
| `/devteam:sync-rules` | Backfill — scans `docs/` for conventions already documented in prose but never cataloged in `reuse-guidelines.md`, then runs `/devteam:rule`'s classify → propose → confirm → append routine per candidate, one confirmation at a time. Suggested after install/update and flagged by `/devteam:health-check` |
| `/devteam:explain` | Glossary on demand — explains a term, acronym, or piece of jargon you saw in the session. Teaches the concept, not just your project: expands every acronym with its translation, then covers origin, what it is, the problem it solves, how it works, an example in your project's language, what it is often confused with and when to use it; draws a mermaid diagram when the term is a shape (a flow, an exchange between parties, a hierarchy, a lifecycle) rather than just a definition. Closes by offering an interactive quiz |
| `/devteam:health-check` | Installation diagnostics — detects every installed provider (Claude / opencode / Codex) and checks each, runs 14 checks (symlinks, scripts, user data, provider config, CodeGraph, CLAUDE.md, .gitignore, preferences, notifier, credentials, memory artifacts, python prerequisite, helper tools — installs any that are missing, docs layout) and closes every finding: it fixes it, asks with a quiz when the fix needs consent (e.g. moving docs out of `.claude/docs/`), or hands over the exact step only you can take — a missing CodeGraph index is built, never skipped. Almost never deletes: anything it can't place is moved to `.dev-team-agents/user-data/legacy/<date>/`, files that hold accumulated knowledge are adapted in place never regenerated, and the sole exception is a confirmed `.pre-migration.bak` whose value already lives in `state.json` |
| `/devteam:adr` | Architecture Decision Record — runs `scripts/new-adr.sh` to scaffold a numbered ADR, then software-architect fills the template |
| `/devteam:update` | Update — checks for a new dev-team-agents release and applies it |
| `/devteam:symlinks` | Symlink repair — detects the OS, repairs links materialized as plain files, and guides the fix when the OS blocks native symlinks |
| `/devteam:version` | Version check — prints the installed dev-team-agents version in the session-start banner layout; one bash call, no agent spawn, minimum token cost |
| `/devteam:insights` | Optimization loop — cost, reliability and review metrics per agent, command and harness version, from the execution traces of every bound project; asks about each evidence-backed suggestion (plan it, dismiss it, later) and never changes the harness on its own |
| `/devteam:status` | Git status snapshot — branch/worktree, unstaged and staged changes, last 5 commits, and totals as formatted markdown tables; one bash call, no agent spawn, minimum token cost. `/devteam:status <branch-name>` inspects that branch instead of the current one |
| `/devteam:up` · `/devteam:down` | Local environment — `/devteam:up` starts it exactly as the project documents it (Docker, native, per service), reusing what already runs for this checkout and confirming the commands first; `/devteam:down` stops it without removing volumes or data. `/devteam:down orphans` previews the isolated worktree stacks whose checkout is gone and removes them only after confirmation. `/devteam:up docker` or `/devteam:up local` picks a mode when several are documented. The first run reads the project's docs and, after a healthy start, records how it runs in `.dev-team-agents/project.json`. The command changes that file but does not commit it for you. Later runs reuse the record until a source it read changes. `/devteam:up refresh` reads the docs again, and `/devteam:up forget` drops this checkout's remembered approvals. The first run cannot remember its answer, because no record exists yet; the next run offers **Run and remember on this machine** (**Stop and remember on this machine** for `/devteam:down`). Start and stop are approved apart. A remembered approval runs without the question while the commands stay the same, and any change to what would run asks again. Setup steps, risky commands, data removal and a `make` command that reaches Docker Compose always ask. Commands are printed before they run, and the provider's own confirmation for Docker starts and stops stays. |
| `/devteam:teardown` | Cleanup of finished work — merged branches are removed without a question; worktrees, their Docker stacks and their processes after one confirmation; volumes only on a separate question (kept by default); temporary session folders, listed with their size, in the same confirmation. A branch needs a merged pull request or 7 idle days, protected branches and anything in use are left alone, and a run with nobody to answer only lists. The provider still shows its own permission prompts |

**Layout previews.** A request that adds or reshapes a screen's layout is offered a visual preview before any code is written. The preview uses the first surface the model offers: a private Artifact page on Claude Code, otherwise a mockup image when the model has an image tool, otherwise a local HTML preview opened in a browser the user can see, which never leaves the machine. Simple label or text edits never trigger it. Drafts stay in the git-ignored `.devteam-tmp/layout-preview/`; only an approved preview is committed under `docs/design/previews/`, in the development docs layout (the gated layout uses its approved design screens instead). See [docs/providers.md](docs/providers.md#visual-preview-capability).

**Usage examples:**

```
/devteam:plan add an export-to-PDF feature for the fueling report
/devteam:backend implement the PDF export endpoint
/devteam:review
/devteam:pr draft
/devteam:explain SPA, SSR, tenant, middleware
```

Model-tier resolution, provider rendering, and Codex-specific orchestration details live in [Harness Architecture](docs/harness.md).

---

### Execute a sprint dependency chain

When a request selects two or more sprints (`/devteam:sprint <scope> --all`, several numbers, or plain language), each sprint runs in a fork of this session, titled `Sprint <n>: <sprint name>`. This is the default (`sprint_execution_strategy=native-forks`); a single sprint runs in the session unless you add `--orchestrate`. Set `sprint_execution_strategy=worktree` to keep the previous `--all` behavior. No surface runs forks on Autopilot yet, so such a request asks once whether to run the forks with you present or to run the sprints here on Autopilot. The mechanism for forks on Autopilot (ADR-0135) ships disabled on every surface: once a surface is enabled after its live probe, its requests run the forks on Autopilot without that question, each fork armed by a one-use grant from the parent run. Codex CLI cannot fork a sprint. The session shows one table, starts the forks, and answers their questions. The parent creates the worktrees and merges only with your yes; forks commit only locally. The request works on Claude, opencode and Codex; the fork needs a surface that can create one.

Claude Desktop, the Claude CLI and opencode have been observed forking, titling and answering a fork. Codex Desktop is proven only for creating a fork, and the Codex CLI cannot run a sprint in a fork because its sandbox blocks the commit. When a fork cannot be made, the session asks how to continue. The procedure is in [sprint-orchestration](skills/shared/sprint-orchestration/SKILL.md).

In an attended run, each merge needs its own yes from you. After a merge, the parent starts the newly ready sprints of your request and only offers the others. After a confirmed merge the parent archives that fork session, unless it shares a worktree with another session; the conversation is kept. `Depends on sprints` records prerequisites; `Conflicts with` records work that cannot run together. A task marked Done is not proof that its sprint was merged. Push, PR and deployment permissions are separate. Existing worktree and subagent execution remains available on all providers.

The Codex unattended orchestration (`skills/shared/sprint-orchestration/references/unattended-codex.md`) is the only unattended route for forks, and it stays Codex-only. It needs hook receipts that show each child was admitted and a consent answer the hooks can see; without them the run does not start. A local integration is authorized only in that unattended flow. The [native smoke test](docs/development/sprint-fork-native-smoke.md) verified fork isolation but did not observe the required local hooks on the tested Desktop surface, so unattended execution stays blocked there.

## Agents

The team has **18 agents** covering the full lifecycle. Full details in the [Agent Reference](docs/agents.md).

Agents answer in plain language: the answer comes first, with common words and no step-by-step narration. Agents and commands no longer print a run banner. The model sees only an allowlisted set of skills in its listing; the other skills still load by path. On opencode the listing change is not yet confirmed at runtime.

**Planning & architecture**

| Agent | What it does |
|-------|-------------|
| `product-analyst` | Lead of planning — turns a request into a closed, **business-level** requirements document ready to become sprints |
| `orchestrator` | High-level coordinator that runs **as the main session** (never spawned): routes work to the specialists, relays between them and you, and supervises what they hand back. Started by `/devteam:orchestrate`, the opencode agent switcher, or the `orchestrator_default` preference (Claude Code) |
| `software-architect` | System design, trade-offs, API contracts, design patterns, and ADRs |
| `database-specialist` | Schema design, migrations, and query optimization |

**Implementation**

| Agent | What it does |
|-------|-------------|
| `backend-developer` | Server-side code — APIs, services, business logic |
| `frontend-developer` | Client-side code — screens, components, UI flows |
| `mobile-developer` | Mobile features — React Native, Expo, Flutter, native iOS/Android; builds in what App Store and Google Play review require (account deletion, purpose strings, store billing, privacy manifest) |
| `ui-ux-designer` | Design system, UX flows, and visual decisions |
| `seo-specialist` | SEO quality gate — technical, on-page, Core Web Vitals, structured data, AI search (AEO/GEO) |
| `devops-specialist` | CI/CD, Docker, infrastructure, and deploy scripts |

**Quality & review**

| Agent | What it does |
|-------|-------------|
| `code-reviewer` | Entry-point reviewer — routes to the backend/frontend reviewers and synthesizes a single verdict |
| `backend-reviewer` | Deep structural review of backend changes |
| `frontend-reviewer` | Deep structural review of frontend changes |
| `qa-specialist` | Validates product behavior, user flows, and regression risk; checks screens in a browser with screenshots, and video when needed; for an iOS or Android release, audits the app against App Store and Google Play review rules before submission |
| `security-specialist` | Security audits, vulnerability analysis, OWASP concerns |
| `backend-test-specialist` | Writes and maintains backend tests |
| `frontend-test-specialist` | Writes and maintains frontend tests |

**Enablement**

| Agent | What it does |
|-------|-------------|
| `technical-writer` | Docs, changelogs, runbooks, release notes, and PR descriptions |
| `setup-assistant` | Configures dev-team-agents for a project and runs health checks |

---

## How to Use Agents

Agents are invoked by naming the role in your message:

```
"As the product-analyst, analyze this PRD: [document]"
"As the software-architect, define the architecture for this project."
"As the backend-developer, implement [task]"
"As the code-reviewer, review the changes in [files]."
```

---

## Common Tasks

Pick the command that matches your goal — the lifecycle handling (new project, bug fix, maintenance, inherited code, security patch) is now built into the agents, no separate workflow command needed.

| Goal | Command |
|------|---------|
| Plan a feature / new project | `/devteam:plan` |
| Fix a bug | `/devteam:fix` |
| Refactor | `/devteam:refactor` |
| Security audit / patch | `/devteam:security` |
| Architecture decision, inherited/maintenance change | `/devteam:architect` |
| Overnight or unattended work on an approved plan | `/devteam:autopilot` |
| Code review before merge | `/devteam:review` |

Each scope-specific concern (design, fullstack, mobile, refactor, review) is handled by its dedicated `/devteam:<scope>` command, which delegates to the right agent — no separate workflow directory.

---

## Committing the Installation

Because `install.sh` downloads a tarball (not a git clone), `.dev-team-agents/` has no nested `.git` folder. **Commit it directly** so your whole team gets the agents on `git pull`:

```bash
git add .dev-team-agents/ .claude/agents/ .claude/skills/ .claude/commands/ .claude/settings.json
git commit -m "chore: add dev-team-agents"
```

Worktree isolation, notification thresholds, language settings, and other local runtime knobs now live in [User Preferences](docs/user-preferences.md).

`devteam bind`, `sync`, `update` and `doctor` create `.dev-team-agents/credentials.local.json` from the template when it is absent and git ignores it; they never overwrite it (ADR-0077). For staging/production access structure, see [Credentials Reference](docs/credentials.local.md).

---

## Agent Memory

Agents start each session with no memory of previous ones. Five layers minimize context loss, each holding one kind of thing:

| Layer | Where | Holds | Lifespan |
|-------|-------|-------|----------|
| Structural | `docs/project.md`, `docs/development/` | Stack, architecture, standards | Rewritten — always describes now |
| Episodic | `<memory-dir>/session-summary.md` (pointer in `.dev-team-agents/memory-dir`) | What happened, in order; interactive compactions add bounded six-field checkpoints; Codex remote-v2 uses one isolated public-only model call and records an incomplete occurrence if it fails | Decays after ~30 days; legacy entries remain readable |
| Semantic | `docs/wiki/` | What isn't derivable from the code | Permanent; superseded, never deleted |
| Decisional | `docs/development/adrs/` | Why a hard-to-reverse or trade-off choice was made | Permanent and immutable |
| Mechanical | `.codegraph/` (CodeGraph plugin) | Where things are in the code | Regenerated |

**One question decides where something goes: is it derivable by reading the code?** If yes, it isn't written down at all — that rule is what keeps the memory from becoming a second, aging source of truth that contradicts the repository.

- **Session summary** — written at the end of any session where files changed; a `Stop` hook enforces it. Before old entries are trimmed, agents check whether the decisions in them were ever promoted to an ADR or wiki entry, and tell you which weren't rather than dropping them silently.
- **`devteam memory`** — writes and reads the session summary through the CLI: `devteam memory add` (JSON on stdin), `search`, `show --latest`, `transcript <id>` (the redacted turns of the session that wrote an entry) and `status`. Session start shows one `Last session on this branch` line that points at `devteam memory show`. Rotation runs on the next write through the memory module, so the file needs no hand trimming when the CLI is available.
- **Wiki** — `docs/wiki/README.md` is a keyword index, one row per entry. Agents grep it for the task at hand and open only what matches, so a wiki with 200 entries costs the same at startup as one with 5.
- **ADRs** — create one with `bash .dev-team-agents/scripts/new-adr.sh "title"`. It follows an existing `docs/adr/` series, prints the directory with `--dir`, and adds the ADR's row to the ADR index (`README.md` in that directory). The wiki and ADR indexes are checked at the end of each session when a session touched them. An ADR can name the paths it governs in an `**Applies to:**` line; when a session changes one of them, the agent is reminded to re-read that ADR ([ADR-0039](docs/development/adrs/0039-adrs-declare-the-paths-they-govern-and-a-stop-hook-names-them-when-those-paths-change.md)).
- **`/devteam:learn`** — promotes what a session learned from the episodic layer into the durable ones.

Nothing in this system deletes knowledge automatically. The episodic layer is the sole exception, by design, and the promotion check above is what guards it.

## What the Agent Receives Automatically

Hooks put a few short lines in front of the agent without being asked. Each one comes from your project's own records, and each can be switched off with `devteam prefs set <key> false --scope project` (the generated `.dev-team-agents/resolved/preferences.json` is rewritten from your preference layers, so do not edit it):

| When | What arrives | Switch off |
|------|--------------|------------|
| You send a prompt | Up to 5 pointers to the ADRs, wiki entries and reuse rules whose keywords match the prompt: a path and a "read it when" line, never the body ([ADR-0048](docs/development/adrs/0048-a-context-hints-channel-and-deterministic-per-prompt-recall-from-the-retrieval-indexes.md)) | none (the opt-out was removed) |
| You run `/devteam:pr` or `/devteam:push` | `devteam check` compares the branch diff with the base branch's accepted ADRs and reuse rules first. A conflict asks you to fix it, justify it in the PR body, or abort ([ADR-0049](docs/development/adrs/0049-devteam-check-compares-a-branch-diff-with-base-branch-decisions-before-a-pr.md)) | `check_active: false` |
| A shell command fails and a later retry succeeds | On the next failure of that command: "this failed before; what fixed it". The ledger is machine-local ([ADR-0051](docs/development/adrs/0051-a-machine-local-repair-ledger-turns-repeated-command-failures-into-hints.md)) | `repair_hints_active: false` |
| You edit a file that a teammate changed on an unmerged branch | A warning naming the branch and its author ([ADR-0052](docs/development/adrs/0052-teammates-unmerged-branches-are-cached-locally-to-warn-about-overlapping-edits.md)) | `branch_overlap_active: false` |

Claude Code and Codex show a repair or overlap hint right after the tool call. opencode shows it at your next prompt.

**Mining your history.** When `/devteam:setup` onboards a new project, it can propose rules from two sources: corrections you repeated on at least two different days, and review threads on merged PRs that the author resolved. Each candidate needs your yes. Nothing is written without it ([ADR-0050](docs/development/adrs/0050-setup-mines-local-session-transcripts-and-pr-review-threads-into-proposed-rules.md)). You can also list the candidates yourself with `devteam mine sessions` and `devteam mine reviews`.

---

## Plugins

Optional integrations declared by manifests. The **Plugins** section, in the sidebar's **Extensions**
group beside **Integrations** (All projects scope), manages **RTK** and **Context Mode** globally. Installing downloads the managed tool once; enabling
or configuring applies across this machine's bound projects, including future binds. **CodeGraph**
stays in each project's **Plugins** tab. Installation and enablement remain separate actions.

Cards open details with requirements, compatibility, references and controls. Installation shows
progress, verification and a persistent result; failures remain visible with a retry path. Long
paths and links wrap inside the dialog.

Global plugins come from the store's current core; project plugins follow the project's selected
core. Rebuilding the app alone cannot update either catalog. For unpublished plugins, install a
new development pre-release and select the appropriate core. A project pinned to an older runtime
can require an update before a global plugin applies; reconciliation reports those projects.

**CodeGraph** — indexes the code into a local graph (`.codegraph/`, ignored by git) and serves it to agents through an MCP server that keeps the index current while a session runs. Enabling it adds the `codegraph` server to every provider the project is bound to (`.mcp.json`, `.opencode/opencode.json`, `.codex/config.toml`), with its telemetry off:

```bash
devteam tools install codegraph         # the pinned, sha256-checked release bundle
devteam plugin enable codegraph         # writes the MCP server into each bound provider
devteam plugin run codegraph index      # build the index now
devteam plugin global install rtk  # install once, without enabling it
devteam plugin global enable rtk   # apply to all bound projects on this machine
```

Enabling it also writes a short CodeGraph section into `CLAUDE.md` and `AGENTS.md`, between `<!-- devteam:plugin codegraph -->` markers, so every agent knows the index is there; disabling removes it. Restart the agent session afterwards so it loads the server. A plugin can declare one MCP server and one instruction file in its manifest, and `bind`, `sync` and `unbind` keep both in step on every provider ([ADR-0075](docs/development/adrs/0075-plugins-declare-mcp-servers-and-codegraph-replaces-graphify.md), [ADR-0083](docs/development/adrs/0083-plugins-declare-an-instruction-block-written-into-each-provider-s-instruction-file.md)).

The Graphify plugin was removed. A project that had it enabled keeps its `plugin-settings/graphify.json` and `graphify-out/`; `bind`, `sync` and `doctor` say so and point at CodeGraph. Once CodeGraph is enabled, the `GRAPHIFY:` line leaves the `## dev-team-agents` section and `graphify.json` moves to quarantine; `graphify-out/` is never touched.

RTK and Context Mode belong to **Token efficiency**, and CodeGraph to **Code intelligence**.
Global settings are machine-local. Existing project settings are preserved; reading the catalog
never promotes an old project enablement to every project. An explicit global setting takes
precedence. Global changes reuse the canonical provider writers and report projects that could
not be reconciled, rather than claiming complete success. Context Mode retains a separate context
for each project; it does not install native session hooks or promise session continuity.
Managed installation accepts only the manifest's pinned tool, never an arbitrary download command
or an upstream global installer. A missing requirement that the CLI maps to a pinned tool can be repaired with `devteam plugin install <name> --requirement <binary>`, including from the desktop app. The app never executes `install_hint` text. Failed, skipped, or missing tool results remain failures and can be retried, and repairing one requirement does not make the plugin ready while another is missing. Existing CodeGraph copies found on `PATH` remain valid. Its index action handles the Windows `.cmd` launcher, so rebuilding does not require switching to PowerShell. See [plugins/README.md](plugins/README.md) for authoring and CLI use.

---

## Third-Party Skills

Community skills vendored for the design, frontend, writing and security agents, kept apart from the framework's own skills in `skills/third-party/` and shipped with every install, on every provider:

| Skill | Upstream | License | Used for |
|---|---|---|---|
| `ui-ux-pro-max` | [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | MIT | Visual direction, palettes, font pairings, design systems |
| `impeccable` | [pbakaus/impeccable](https://github.com/pbakaus/impeccable) | Apache-2.0 | Design critique, audit and polish of existing screens (instructions only) |
| `emil-design-eng` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Animation, interactions and component feel when building UI; motion review goes to `improve-animations` |
| `improve-animations` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Reviewing, speeding up, finding and removing motion; its `interrupt` mode fixes how motion behaves when the user interrupts it |
| `choreograph` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Several elements moving together: sequence, overlap, interruption and timeline |
| `review-animations` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Deprecated in 2.63.0: use `improve-animations` (`review` / `performance`). Still shipped unchanged; removed in 2.64.0 |
| `break-ui` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Stress-testing UI with realistic worst-case data |
| `mobile-native` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Making a web app feel native on a phone |
| `animation-performance` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | Deprecated in 2.63.0: use `improve-animations` (`review` / `performance`). Still shipped unchanged; removed in 2.64.0 |
| `stop-slop` | [hardikpandya/stop-slop](https://github.com/hardikpandya/stop-slop) | MIT | Removing AI writing patterns from PR descriptions, review comments, release notes and READMEs |
| `security-audit` | [cloudflare/security-audit-skill](https://github.com/cloudflare/security-audit-skill) | MIT | Source-first vulnerability review and full codebase security audits |
| `modern-web-guidance` | [GoogleChrome/modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance) | Apache-2.0 | Web platform guides: native components, CSS, forms, performance, client-side security (guides only) |

`ui-ux-designer`, `frontend-developer` and `frontend-reviewer` load the one a task calls for through `skills/design/third-party-design-skills/SKILL.md`. `technical-writer` and the PR review comment load `stop-slop` through `skills/shared/third-party-writing-skills/SKILL.md`, which keeps it off rule files, commit messages, ADRs and specs and turns off the upstream bans that clash with them: on `always`/`never`, adverbs, passive voice and em dashes. `security-specialist` loads `security-audit` as guidance through `skills/security/third-party-security-skills/SKILL.md`; a full audit with its parallel hunters and independent verifiers runs only from `/devteam:security`, which asks before spending the agent budget, and its two validators run only with a Node already installed. `frontend-developer`, `frontend-reviewer` and `security-specialist` read the `modern-web-guidance` guide a task calls for through `skills/architecture/third-party-web-skills/SKILL.md`. Its command-line tool is not shipped and a hook refuses to run it, because it is an unpinned package that reports usage to its publisher; a feature that is not Baseline Widely available follows your project's `**Browser Support:**` line, or the guide's fallback when there is none. Beneath that layer, every agent follows the framework's own `skills/shared/ai-writing-signs/SKILL.md` for prose a person reads, in any language: never-produce rules built from Wikipedia's catalog of signs of AI-generated text, including fabricated citations and leaked chatbot tokens. Your project's rules and design system still win. Each skill is pinned by commit and content hash in `skills/third-party/sources.json`. `impeccable` ships as instructions only: its launcher, which downloads a binary, is not included. If your project already has its own copy of one of these skills in `.claude/skills/`, bind keeps yours and warns. Details: [skills/third-party/README.md](skills/third-party/README.md) and [ADR-0047](docs/development/adrs/0047-third-party-skills-are-vendored-apart-from-the-framework-s-own-and-pinned-by-commit-and-content-hash.md).

---

## Coexistence & Customization

Project-level overrides, precedence rules, and customization guidance now live in [Harness Architecture](docs/harness.md).

---

## Troubleshooting

**Agents are not recognized by the CLI** — verify the symlink exists: `ls .claude/agents/dev-team/` (Claude Code), `ls .opencode/agents/` (opencode), `ls .codex/agents/` (Codex CLI). If missing, re-run that provider's installer from your project root.

**Skills are not loaded** — check that `.claude/skills/` (or `.opencode/skills/`, `.codex/skills/`) contains symlinks. Re-run the installer to restore broken links.

**Windows: the whole dev-team is missing (no `/devteam:*`, no agents, no skills)** — on Windows without Developer Mode, git/MSYS writes symlinks as plain ~62-byte text files: the `.claude/` links for the Claude Code install, and the `skills/` link under `.opencode/` or `.codex/` for the other providers. `git-bash`'s `ls -la` still shows them as `lrwxrwxrwx`, but the CLI sees plain files, so nothing loads. Confirm with `test -L .claude/commands/devteam && echo link || echo broken`. Repair the Claude tree by running `bash .dev-team-agents/scripts/fix-symlinks.sh` — it repairs automatically when it can, and otherwise prints three options: (1) enable **Developer Mode** (Settings → System → For developers — recommended, no admin), (2) run `git config core.symlinks true && git checkout -- .claude` once in an **elevated PowerShell**, or (3) run **your CLI as administrator** (fully close it first, including the tray icon). For opencode and Codex, re-run that provider's installer once native symlinks are enabled. Restart your CLI after repairing so it re-indexes the dev-team. If `fix-symlinks.sh` prints `[DEVTEAM:SYMLINK_COMMIT_NEEDED]`, the fix worked locally but the committed blob is still a plain file — `git add`/`git commit` the paths it lists, or the same links break again on your next checkout, pull, or a teammate's fresh clone.

**Update check seems stuck / not firing** — the check runs once per session from `SessionStart` (`scripts/hooks/session-start.sh`), not on every tool call. Verify `.dev-team-agents/user-data/state.json` is a writable file (not a directory) and that `session-start.sh` is executable — the `last_update_check` key lives there now.

**Notifications and the task board reach the desktop app.** A provider shows none of a hook's stdout to the user (`SessionStart` output is model context, `Stop` output is not displayed), so hooks capture task updates and queue notifications instead — context window, uncommitted work, stale docs, updates, the tip of the day. Native notices use `Notification.IM` on Windows or `Ping` on macOS; system volume and focus settings remain authoritative, and Pause suppresses banner and sound. The desktop app shows:
- **Notifications** as system alerts, even with its window closed, titled `<project> | Dev Team Agents` (or `Dev Team Agents` for an update). A click on an update notice shows an **Update now** button; a click on "health check never run" opens the project and runs the check. A session that stops for your answer or approval raises one too, on every provider. Full catalog: [docs/notifications.md](docs/notifications.md)
- **Board** — a Kanban view of every task the agents create, from every bound project, with time spent in each step, when each task was created and, once done, when it finished; the Direct work card carries the session's title and follows its renames. Sessions are captured automatically by hooks for Claude Code, Codex and opencode; approved plan steps and spawned agents both become tasks there (built-ins and review/QA agents excluded; on Codex, plan steps need `[tools.update_plan] enabled = true`, which `devteam doctor` checks), and whatever the session does itself lands on one **Direct work** card per session, listing the prompts that triggered it — in progress when it changes something (an edit, a commit), in To Do when it only reads (a check, a search), hidden after a configurable lifetime if nobody follows up. The board is read-only. A project's board has five columns side by side — To do, In progress, **In Review**, **PR/MR Created**, Done — in one row that scrolls sideways when the window is narrow; a task enters **In Review** only when a review is triggered, shows its review findings there, and leaves when the review passes or its findings are fixed; it enters **PR/MR Created** when a PR or MR is made. Tasks show PR/MR badges (clickable) and issue badges (Jira, GitHub — clickable) that link to your tracker. CLI equivalent: `devteam tasks list` and `watch`.

The desktop app's **About Dev Team Agents** window shows the app, Electron, CLI, harness and JSON-contract versions separately. It checks for an `app-v*` release whenever it opens. A signed packaged build can download the verified update and restart to install it; an unsigned beta can discover a newer version but keeps the install manual. This application update is independent from `devteam update`, which updates the harness store.

Without the app, notifications and task records wait in the queue: `devteam notifications list` and `devteam tasks list` show them. Details: `CLAUDE-md/notifications.md`.

**`setup-assistant` ran but the `## dev-team-agents` section is missing from CLAUDE.md** — tell your CLI: `"As the setup-assistant, the dev-team-agents section is missing from CLAUDE.md — please add it."`

**An agent executed without showing a plan first** — check your project CLAUDE.md for any instruction that conflicts with plan mode.

**Windows: `devteam update` fails with FileNotFoundError on a long path** — Python's `tarfile` cannot write a path longer than 260 characters under `%TEMP%` on Windows, and versions 2.50.0 to 2.54.0 shipped a file whose path reached that limit. Run this from an MSYS2 or Git Bash shell to point the temp folder at a short directory: `mkdir -p /c/t && TMPDIR='C:\t' TEMP='C:\t' TMP='C:\t' devteam update`. Alternatively, set `HKLM\SYSTEM\CurrentControlSet\Control\FileSystem\LongPathsEnabled` to `1` as administrator, then open a new shell; this works only with a long-path-aware Python, such as a python.org build. Details: `docs/wiki/windows/python-tarfile-hits-max-path.md`.

**My projects disappeared from the desktop app or `devteam list`** — machine ids created before CLI 2.56.0 could be issued again each time the app and the terminal resolved the computer's host name differently. One computer can then have several machine record sets (`data/machines/<id>/`), each holding some of your projects. Nothing is lost; the records sit under other ids. To recover:

1. Back up the store first: `devteam export --all --to <path>`. Run `devteam path` to see the store location.
2. Run `devteam doctor`. It warns only about a record set that holds something this machine can recover: a project it lacks, or a session when this machine has none. Empty sets and sets with nothing this machine lacks are counted on its OK line and need no action. A set whose registry cannot be read still warns if it holds a session and this machine has none.
3. Run `devteam machine adopt <id>` for the record set that holds most of your projects.
4. For each other record set, run `devteam machine merge <id>`. This is a dry run and writes nothing. Read the plan, then run `devteam machine merge <id> --apply` to copy. Merge never deletes, moves or overwrites; a conflicting record is reported and skipped.
5. Run `devteam sync --all`. Copied projects keep pointers into the old record set until sync runs.

Reference: `CLAUDE-md/cli.md`, the `machine` commands.

**An AI tool cannot run a workflow on its own on Windows** — the desktop app and `devteam workflow run` run a workflow unattended only inside a bounded session. Claude Code cannot do that on native Windows, because it has no sandbox there. opencode cannot do it on any system, because it refuses the shell commands devteam needs. Both tools work normally in a terminal session. To run a workflow unattended on Windows, use Codex, which has its own Windows sandbox and needs a one-time setup that the app shows, or run the workflow command in a terminal session of Claude Code or opencode. Before a Codex session on Windows, devteam checks that the sandbox can read the devteam harness. When it cannot, the run stops before the session and names the folder. `devteam store access --repair` gives Codex's sandbox group read access to devteam's `core` folder and to the two working folders that a pre-run check and a tool run with no project use. It also gives read-attributes on the folders above them, and nothing else in the data folder. `devteam store access` alone just reports. The app's **Repair access** button runs the same command after a confirmation. If the repair does not report success, run the tool in a project without the check. As an alternative for a project run, `devteam bind --mode copy` keeps a copy of the harness inside the project, where the sandbox can read it. Copy mode applies only to runs in a bound project, not to a pre-run check or a tool run with no project, and it costs disk space: each sync moves the old copies to a quarantine that nothing empties (ADR-0137).

**A folder named `.dev-team-agents` was bound as a project** — the harness folder is not a project root. Unbind it by id, because the path form refuses it: run `devteam list` to find the id, then `devteam unbind --project-id <id>`. Binding a `.dev-team-agents` folder now binds its parent instead. The bind is refused when that parent is your home folder or a filesystem root.

**The desktop app cannot check for updates, or it is read-only (Windows)** — an update check can fail with a GitHub rate-limit message when many requests come from one network. The app's error and read-only messages include a link to the releases page. Download the new app installer from that page and run it. Unsigned builds are published as pre-releases, and the app checks the pre-release track for them.

---

## Anonymous Telemetry (BETA)

dev-team-agents can collect **anonymous, aggregate usage data** to help us understand which agents and commands are most valuable. **It is disabled unless you turn it on.**

**Consent:** the installer asks once, on first install, by opening your terminal directly — so the prompt shows up even on the `curl … | bash` path. Answering `n`, not answering within 60 seconds, setting `DEVTEAM_NONINTERACTIVE=1`, or having no terminal at all each leave it **disabled**. Nothing is queued or sent until `preferences.json` says `"telemetry": true`.

**What is collected** (only when enabled): agent/command names, install and update events, session counts, OS family, and installed version. No code, file paths, project names, or personal data is ever collected.

**Change it at any time** — in a project bound with `devteam bind`, from the desktop app's project settings or with `devteam prefs set telemetry false --scope project` (`true` to opt in). A v2 install that is not bound yet still reads `.dev-team-agents/user-data/preferences.json`; `devteam bind` imports that file into the project's preferences and moves it out of the project:

```json
{ "telemetry": false }
```

Full details in [PRIVACY.md](PRIVACY.md).

---

## Contributing

1. Fork the repository
2. Create a branch: `fix/agent-name-improvement` or `feat/new-skill`
3. Follow the authoring standards in `CLAUDE.md`
4. Open a PR with a clear description of what changed and why

---

## Visual Reference Library

An 800-reference library of websites for 20 business segments and 60 animation effects, shipped as the `visual-reference-library` skill to every bound project on every provider. The effects are in the skill's `efeitos/` folder; the effect tools and demo page stay in the repository. `ui-ux-designer` and `frontend-developer` use it for public sites that have no visual direction yet, and it ranks below the client's own facts. The notes are in pt-BR. The repository's MIT license covers our own text and effects; it does not cover the third-party works the references link to, which stay with their authors.

## License

MIT
