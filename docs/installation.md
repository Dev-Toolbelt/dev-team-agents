# Installation — Advanced Options

This document covers version pinning, updates, language configuration, automatic updates, and notification tuning. For the one-line install, see the [README](../README.md#how-to-install).

> **Scope — the Claude Code install** (`scripts/install.sh`). Claude-specific paths such as `.claude/` and `.claude/settings.json` are correct here and are not the only installation path. For the other supported CLIs see [install-opencode.md](install-opencode.md) and [install-codex.md](install-codex.md).

---

## Install a Specific Version

```bash
curl -sSL https://raw.githubusercontent.com/Dev-Toolbelt/dev-team-agents/main/scripts/install.sh | bash -s v1.0.0
```

Replace `v1.0.0` with any published tag. Available tags are listed on the [GitHub releases page](https://github.com/Dev-Toolbelt/dev-team-agents/releases).

---

## Update to Latest

After the first install, update by running:

```bash
.dev-team-agents/scripts/update.sh
```

The script downloads the latest release tarball, replaces the package directory, and re-creates symlinks. Your `user-data/` directory is never touched during updates.

---

## Pin to a Specific Version / Downgrade

```bash
.dev-team-agents/scripts/update.sh v1.0.0
```

Pass any version tag to install that exact version regardless of what is currently installed.

---

## First-Run Setup

After installing the CLI, set up your first project with:

```bash
devteam start
```

This command:
1. **Detects** your machine (git, Python, installed providers)
2. **Suggests** a project type (new, unfinished, maintenance)
3. **Sets the project up** with defaults and prints the five commands to start with and a read-only first task (`audit` or `review`) to run in your provider

All detected values can be overridden with flags:
- `--path <dir>` — project directory (default: current directory)
- `--provider claude|opencode|codex` — override the detected CLI provider
- `--type new|unfinished|maintenance` — override the project type suggestion

**To inspect what would be detected without running the setup:**

```bash
devteam detect [--path <dir>]
```

This reports the stack, providers on your machine, providers the project uses, and the suggested project type, all in JSON when `--json` is passed.

**To check machine prerequisites only:**

```bash
devteam doctor --machine
```

This reports git, Python and providers, each with a `fix` command when needed and an `auto_fixable` flag. The desktop app offers a "Fix" button only for auto-fixable findings.

---

## Where preferences live

Every setting below is a key in the preference schema (`scripts/lib/preferences-defaults.json`). Where you change it depends on how the project is installed:

- **A project bound with `devteam bind`** — preferences cascade defaults → global → project, the project layer lives in the store, and agents read the generated `.dev-team-agents/resolved/preferences.json` (never edit that file; the next `bind`/`sync` rewrites it). Change a value with:

  ```bash
  devteam prefs set <key> <value> --scope project   # this project only
  devteam prefs set <key> <value> --scope global    # every project on this machine
  devteam prefs list                                # every key, its value and the layer it came from
  ```

  or from the desktop app: click the project's name to open its settings. If the project still had a v2 `.dev-team-agents/user-data/preferences.json`, `devteam bind` imported it into the project layer and moved the file to the store's quarantine.
- **A v2 install that is not bound yet** — edit `.dev-team-agents/user-data/preferences.json` directly.

The JSON snippets below show each key and its value; apply them whichever way fits your install.

---

## Automatic Updates (opt-in)

Enable automatic updates so the daily check applies new versions instead of just notifying:

```bash
.dev-team-agents/scripts/update.sh --enable-auto
```

Disable at any time:

```bash
.dev-team-agents/scripts/update.sh --disable-auto
```

You can also set the `auto_update` preference (see [Where preferences live](#where-preferences-live)):

```json
{ "auto_update": true }
```

Auto-update applies to this vendored (v2) install only. A project bound with the `devteam` CLI, one that has `.dev-team-agents/project.json`, is never updated from a hook: the daily check notifies, and you run `devteam update`. `install.sh` and `update.sh` refuse to run in a bound project.

The update check runs once per day. The interval is configurable:

```json
{ "update_check_interval_hours": 24 }
```

---

## Language Preference

During installation the installer asks which language agents should use when talking to you. Plans presented for approval and all direct responses use the configured language. Documents (ADRs, changelogs, code comments) always remain in English.

Update it at any time through the `language` preference (see [Where preferences live](#where-preferences-live)):

```json
{ "language": "pt-BR" }
```

Common values: `en` · `pt-BR` · `es` · `fr` · `de` · `ja` · `zh-CN`

---

## Notification System

Agents and hooks emit notifications in the DEV TEAM AGENTS format throughout your sessions:

- **ℹ️ info** — rotating tips and best practices (one per session)
- **⚠️ warning** — context window approaching limit, stale docs, missing config
- **🚨 critical** — context window at limit, broken installation

Configure these preferences (see [Where preferences live](#where-preferences-live)):

```json
{
  "context_window_percent_warning": 55,
  "context_window_percent_limit": 60,
  "suppress_notifications": false,
  "model_max_tokens": 0
}
```

| Key | Default | Purpose |
|-----|---------|---------|
| `context_window_percent_warning` | `55` | % at which a warning is emitted |
| `context_window_percent_limit` | `60` | % at which a critical alert is emitted |
| `suppress_notifications` | `false` | `false` / `true` / `["info"]` |
| `model_max_tokens` | `0` | Context window for the percentage. `0` = auto (the window of the model that runs); a number pins it |

Set `suppress_notifications` to `true` to silence all notifications, or to `["info"]` to suppress only tips.

Context window warnings read the last transcript usage entry's cache/input token counts (from the Stop hook payload) — the exact size of the context sent on the most recent API call, no multiplier needed. The retired `transcript_multiplier` key is no longer in the schema; one left in an older `preferences.json` is ignored. Set `model_max_tokens` to match your model's actual context window if you switch to a non-200k model.

### Worktree & Docker isolation

Control how coding agents isolate their work with these preferences (see [Where preferences live](#where-preferences-live)):

```json
{
  "worktree_active": false,
  "worktree_base_branch": null,
  "worktree_commit_action": "ask",
  "worktree_path": ".worktrees",
  "worktree_docker_isolate": true
}
```

| Key | Default | Purpose |
|-----|---------|---------|
| `worktree_active` | `false` | When `true`, agents create a git worktree per task **without asking** |
| `worktree_base_branch` | `null` | Base branch for new worktrees (`null` = auto-detect the repo default branch) |
| `worktree_commit_action` | `"ask"` | What `/devteam:commit` does in an active worktree: `ask`, `finalize`, `rebase`, or `commit-only` |
| `worktree_path` | `".worktrees"` | Where worktrees are created (`<path>/<context>/<title>`) |
| `worktree_docker_isolate` | `true` | With `worktree_active` and a Docker Compose project, spin up an isolated stack per worktree (namespaced containers/volumes/networks, ports not published) |

The per-session file `.dev-team-agents/.worktree-session` overrides these defaults for a single task. On merge, agents rebase onto the base branch, merge, and tear down only the worktree and its isolated Docker stack. All four keys are auto-backfilled with these defaults on every session if missing.

---

## Versioning

This repository uses semantic versioning via git tags (`v1.0.0`, `v1.1.0`, `v2.0.0`).

- Updates are released as tags — no auto-update on every commit
- A hook checks for new versions daily via the GitHub API (configured automatically by `install.sh`)
- By default the system only notifies — run `update.sh` to apply, or enable auto-updates as above

**Version bump policy:**
- Breaking changes (agent behavior changes, removed skills) → major
- New agents or skills → minor
- Fixes and clarifications → patch

---

## Signing In to Your Account

An account is required to use dev-team-agents. After installation, sign in once per machine:

```bash
devteam auth login
```

You'll be prompted to choose a sign-in method:

| Method | Details |
|--------|---------|
| **Email (passwordless)** | Receive an 8-digit code by email; type it to sign in. No password to remember. |
| **Email + password** | Create an account: email and password (10–64 characters). |
| **Google OAuth** | Sign in with your Google account. Opens your system browser with PKCE security. |
| **GitHub OAuth** | Sign in with your GitHub account. Opens your system browser with PKCE security. |

Your refresh token is stored in the Keychain on macOS and with DPAPI on Windows; on Linux it is a 0600 file, reported as insecure by `devteam auth status`. The access token is never persisted. After signing in, you can work **offline for up to 7 days** without a network connection. An online check is required after that to refresh your license.

**In this release**, the account requirement is announced but not enforced — you'll see a banner reminder, but commands run anyway. **The next minor release will enforce it**, blocking gated commands until you sign in.

### Manage your account

- **Sign out** (revoke the session): `devteam auth logout`
- **Check status** (online and offline): `devteam auth status` or `devteam auth status --offline`
- **View profile** (email, display name, linked identities): `devteam auth profile show`
- **Update display name**: `devteam auth profile update --name "Your Name"`
- **Change password**: `devteam auth password change`
- **Reset password**: `devteam auth password reset --email <address>`
- **Link a sign-in method** (Google/GitHub to an existing account): `devteam auth profile link`
- **Delete account** (irreversible): `devteam auth delete`

See [`PRIVACY.md`](../PRIVACY.md) for what data we collect and [`TERMS.md`](../TERMS.md) for the terms of use.

---

## Directory Layout After Install

```
.claude/
├── dev-team-agents/        ← extracted from tarball (no .git — safe to commit)
├── user-data/              ← user state and config (preserved across updates)
│   ├── preferences.json        ← language, thresholds, notification settings (gitignored; imported into the store by `devteam bind`)
│   ├── graphify.json           ← left by the retired Graphify plugin — kept, nothing reads it (ADR-0075)
│   ├── session-summary.md      ← gitignored
│   └── state.json              ← consolidated state markers (installed_version, last_update_check, etc.) — gitignored
├── agents/
│   └── dev-team/           ← symlink → .dev-team-agents/agents/
├── skills/
│   ├── project-context/    ← symlink → skill directory
│   └── ...                 ← one symlink per skill
├── commands/
│   └── devteam/            ← symlink → commands/ (invoke as /devteam:plan etc.)
└── settings.json           ← hook dispatchers configured automatically
```

## Committing the Installation

Because `install.sh` downloads a tarball (not a git clone), `.dev-team-agents/` has no nested `.git` folder. **Commit it directly** so your whole team gets the agents and skills on `git pull`:

```bash
git add .dev-team-agents/ .claude/agents/ .claude/skills/ .claude/commands/ .claude/settings.json
git commit -m "chore: add dev-team-agents"
```

If you prefer each developer to install locally instead:

```gitignore
# Optional: ignore the installation (each developer installs locally)
.dev-team-agents/
.claude/agents/dev-team/
.claude/skills/
.claude/commands/devteam/
.dev-team-agents/.worktree-session
```

### Windows: symlinks in a committed installation

`.claude/agents/dev-team`, `.claude/commands/devteam`, and every `.claude/skills/<name>` are **symlinks** (git mode `120000`). When a teammate on Windows clones or checks out a repo that committed them, git only creates real symlinks if native symlink support is available — **Developer Mode on, an elevated process, or `core.symlinks=true`**. Otherwise git/MSYS writes each link's target path into a plain ~62-byte text file.

This failure is easy to miss: `git-bash`'s `ls -la` still renders the fake links as `lrwxrwxrwx` (MSYS emulation), but Windows and Claude Code see plain files — so the entire dev-team silently fails to load (`/devteam:*`, agents, and skills all vanish). Confirm the real state with `test -L` rather than `ls`:

```bash
test -L .claude/commands/devteam && echo "link" || echo "broken"
```

Repair it with the bundled helper, which auto-fixes when the OS allows and otherwise prints the three remediation options (Developer Mode, elevated terminal, or running Claude Code as administrator):

```bash
bash .dev-team-agents/scripts/fix-symlinks.sh
```

Restart Claude Code after repairing so it re-indexes commands, agents, and skills. Enabling Developer Mode is the durable fix — it also covers future clones of this and other repos without any admin step.

**A repair can still be undone by your next `git checkout`.** `fix-symlinks.sh` fixes the *working tree* with `ln -s`, but if the link was first committed while symlinks were blocked, the committed blob is itself a plain file (git mode `100644` instead of `120000`) — unaffected by the local fix. Every later checkout, pull, stash, or reset, and every fresh clone by a teammate, restores that broken blob. The script detects this and prints `[DEVTEAM:SYMLINK_COMMIT_NEEDED]` with the exact commands — run them to make the fix permanent:

```bash
git add .claude/agents/dev-team .claude/commands/devteam .claude/skills/<name>
git commit -m "fix: restore dev-team-agents symlinks (were committed as plain files)"
```

From inside Claude Code you can run the same repair as a command — `/devteam:symlinks` — which detects the OS, runs the helper, and walks you through the OS fix when native symlinks are blocked. If the links are broken enough that `/devteam:` commands don't load at all, run the `fix-symlinks.sh` script directly as shown above.
---

## v3 — One Install per Machine (preview)

Everything above describes the **v2 per-project install**, which keeps working and is still what `install.sh` does. v3 replaces it with a single installation per machine that each project binds to, so an update is applied once instead of once per project.

| v2 (this guide) | v3 |
|-----------------|----|
| Framework copied into every project | One versioned store per machine, projects hold two links into it (`scripts/`, `templates/`) |
| `bash .dev-team-agents/scripts/update.sh` per project | `devteam update` once, then `devteam sync --all` |
| Every project moves together | Per-project version pinning and rollback |
| Framework files committed to the product repo | Only `.dev-team-agents/project.json` is committed |

Milestone M1 — store, bind, pinning and v2 migration — is implemented. The CLI has its own installers (ADR-0028): `scripts/install-cli.sh` on macOS and Linux, and `devteam-setup-<version>-<arch>.exe` on Windows, which carries its own Python — see the README's *Global Install* section. The Homebrew tap and the winget package are still to be published. An existing v2 project converts with `devteam migrate` (which previews first, and moves the vendored tree to quarantine rather than deleting it).

> Store layout, bind modes, hook wiring, the `--json` contract and exit codes: [../CLAUDE-md/cli.md](../CLAUDE-md/cli.md)
