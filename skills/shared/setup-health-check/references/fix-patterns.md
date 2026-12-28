# Fix Patterns

## A v3-bound project (`.dev-team-agents/project.json` exists) — read this first

`.dev-team-agents/scripts` and `.dev-team-agents/templates` are **links into the store**, which is
immutable per version. Every fix below that writes under them — `chmod`, a copy, a re-render — would
change the installed version for every project bound to it. In a bound project:

| v2 fix in this file | Use instead |
|---|---|
| `fix-symlinks.sh`, any `.claude/` link repair, `chmod +x` on a framework script | `devteam sync` |
| `install-codex.sh` / `install-opencode.sh` | `devteam bind --provider codex` (or `opencode`) |
| `update.sh` | `devteam update` |

The v2 tools refuse to run in a bound project (`scripts/lib/bound-project-guard.sh`) and name the
command above. `devteam doctor` is the diagnosis to run before and after.

## Auto-fix for `includeCoAuthoredBy`

```bash
python3 -X utf8 - .claude/settings.json <<'PYEOF'
import sys, json
f = sys.argv[1]
with open(f, encoding="utf-8") as fh: data = json.load(fh)
data['includeCoAuthoredBy'] = False
with open(f, 'w') as fh: json.dump(data, fh, indent=2); fh.write('\n')
PYEOF
```

## Auto-fix for a missing `SessionStart` or `PreCompact` hook entry

Same merge shape `install.sh` Step 7 uses (`_inject_hook`) — safe to re-run even if the entry is
already present, since the check above only fires when it's confirmed missing:

```bash
python3 -X utf8 - .claude/settings.json <<'PYEOF'
import sys, json
f = sys.argv[1]
with open(f, encoding="utf-8") as fh: data = json.load(fh)
hooks = data.setdefault('hooks', {})
# Repeat this block once per missing hook_type: "SessionStart" -> session-start.sh,
# "PreCompact" -> pre-compact.sh. Self-hosted (this repo) uses a bare
# "scripts/hooks/<name>.sh" command; an installed project uses
# "env -u BASH_ENV -u ENV .dev-team-agents/scripts/hooks/<name>.sh" instead — match
# whatever command form the existing Stop entry in the same file already uses.
entries = hooks.setdefault('SessionStart', [])
entries.append({"hooks": [{"type": "command", "command": "<matching-command-form>/scripts/hooks/session-start.sh"}]})
with open(f, 'w') as fh: json.dump(data, fh, indent=2); fh.write('\n')
PYEOF
```

Then `chmod +x` both scripts if the executable-bit check above also failed — a hook command
pointing at a non-executable file fails exactly as silently as a missing entry.

## Auto-fix for missing symlinks

Only when the path does **not** exist (MISSING). If the path exists as a plain
file (MATERIALIZED), `ln -s` fails — use the materialized-link fix below.

```bash
# agents symlink
ln -s ../../.dev-team-agents/agents .claude/agents/dev-team

# commands symlink
ln -s ../../.dev-team-agents/commands .claude/commands/devteam
```

## Fix for materialized symlinks (Windows)

When a link exists as a plain text file instead of a symlink (the Windows
"no native symlink support" condition), run the repair helper — never a raw
`ln -s`, which fails because the path already exists:

```bash
bash .dev-team-agents/scripts/fix-symlinks.sh
```

Behavior:
- **Auto-repairs** when the OS allows native symlinks (Developer Mode on, or an
  elevated process): enables `core.symlinks`, re-materializes each broken link
  (scoped `git checkout` if tracked, else `ln -s`), and re-validates. Exit 0.
- **Cannot repair** (native symlinks blocked): exits 3 and prints the 3
  remediation options. Present them to the user with `AskUserQuestion`
  (quiz-first), then auto-run the safe git steps once the blocker clears:

  1. **Developer Mode** (recommended, no admin) — user enables it in
     Settings → System → For developers; agent then runs
     `git config core.symlinks true && git checkout -- .claude` and re-validates.
  2. **Elevated terminal once** — user runs the two git commands above in an
     Administrator PowerShell, then restarts the CLI.
  3. **Run the CLI as administrator** — fully close the app (incl. tray and
     lingering processes), right-click → Run as administrator, re-run the helper.

After any successful repair, tell the user to restart their CLI so it
re-indexes commands, agents, and skills.

## Commit-required symlinks (fix is local only)

`fix-symlinks.sh` also checks, for every link that currently works (whether it
was already fine or was just repaired), whether the git blob tracked at that
path is itself a symlink (mode `120000`) or a plain file (mode `100644`). A
plain-file blob means the link was first committed on a machine where native
symlinks were blocked — `ln -s` fixes the *working tree*, not the committed
blob, so every later `git checkout`/`pull`/`stash`/`reset --hard`, and every
fresh clone by a teammate, restores the broken plain file again.

When the script output contains `[DEVTEAM:SYMLINK_COMMIT_NEEDED]`, it also
prints the exact fix — run it (or have the user run it) to make the repair
durable:

```bash
git add <paths from the script output>
git commit -m "fix: restore dev-team-agents symlinks (were committed as plain files)"
```

Report this distinctly from a plain repair — "fixed locally, but you must
commit or it will recur" — never silently fold it into "nothing to fix" or
"repaired".

> `fix-symlinks.sh` inspects the `.claude/` tree only. On opencode and Codex
> installs the `skills/` symlink under `.opencode/` or `.codex/` breaks the same
> way — check it with `test -L <config-dir>/skills/dev-team-agents` and repair by
> re-running that provider's installer.

## Auto-fix for Codex provider drift

When any of the following Codex checks fail:
- missing or invalid `.codex/hooks.json`
- missing managed hook entries
- missing generated `$devteam-*` skill dirs
- generated `$devteam-*` skill frontmatter names do not match their folder basenames
- legacy project-local `.codex/prompts/devteam-*.md` aliases still exist
- rendered Codex command skills carry a stale structured-choice generation (missing `request_user_input_async`, a pinned "(Plan mode)" phrase, nested backticks around the tool name, a missing `default_mode_request_user_input` hint in optional commands, or missing `/plan` guidance in required ones)
- mismatched `.codex/agents/*.toml` `model` / `model_reasoning_effort`

re-render and reinstall the Codex provider:

```bash
bash .dev-team-agents/scripts/install-codex.sh
```

This is the canonical repair because the Codex install is rendered output. Fixing
individual prompt, skill, TOML, or hook files by hand invites drift from the
canonical source in `agents/`, `commands/`, `skills/`, and `scripts/lib/*.json`.

### Codex Default mode chooser flag

When `codex-default-mode-questions:WARN` is reported, tell the user to add this to
`~/.codex/config.toml`:

```toml
[features]
default_mode_request_user_input = true
```

Never edit `~/.codex/config.toml` or `.codex/config.toml` automatically; that is user
configuration, not a file the installer owns.

## Auto-fix for non-executable scripts

```bash
chmod +x .dev-team-agents/scripts/hooks/pre-tool-use.sh
chmod +x .dev-team-agents/scripts/hooks/stop.sh
chmod +x .dev-team-agents/scripts/hooks/session-start.sh
chmod +x .dev-team-agents/scripts/hooks/stop/01-session-summary.sh
chmod +x .dev-team-agents/scripts/hooks/stop/04-notifier.sh
chmod +x .dev-team-agents/scripts/update.sh
# v2 installs only — see the v3 table at the top of this file. 01-check-updates.sh is
# disabled by design: do not chmod its _disabled- variant
# back into the dispatch convention. See CLAUDE-md/hooks.md § Disabled Hooks.
```

## Auto-fix for .gitignore migration (legacy per-file → directory pattern)

When legacy individual entries are detected, offer migration:

> Your `.gitignore` uses the old per-file pattern for `user-data/`. The current version uses a directory-level ignore (`.dev-team-agents/user-data/`) with a `graphify.json` exception (kept for a file left by the retired Graphify plugin). Migrate automatically?

On confirmation: **replace** the 4 legacy lines with the 3 new entries — a single rewrite of the block, not a delete followed by an append. The 4 legacy paths are all covered by the directory pattern that replaces them, so nothing stops being ignored at any point; a two-step edit leaves a window where `user-data/` is tracked. This is a config rewrite, not a removal — see the No-Destruction Rule in `../SKILL.md`.

Legacy entries superseded by the rewrite:
```
.dev-team-agents/user-data/session-summary.md
.dev-team-agents/user-data/.last-update-check
.dev-team-agents/user-data/.installed-version
.dev-team-agents/user-data/.auto-update
```

New entries to add:
```
.dev-team-agents/user-data/
!.dev-team-agents/user-data/graphify.json
.dev-team-agents/.worktree-session
```

### Malformed single-line entry fix

If a legacy entry like `.claude/user-data/*!.claude/user-data/graphify.json` exists (no newline between the two patterns), separate them:

```bash
sed -i '' 's|\.claude/user-data/\*!\.claude/user-data/graphify\.json|.claude/user-data/\n!.claude/user-data/graphify.json|' .gitignore
```

Then update to the new paths:

```bash
sed -i '' 's|\.claude/user-data|.dev-team-agents/user-data|g' .gitignore
```

## Legacy directory migration

If legacy `.claude/` directories still exist (user-data, docs, context, tasks, dev-team-agents):

| Legacy path | New path | Action |
|---|---|---|
| `.claude/user-data/` | `.dev-team-agents/user-data/` | `mv .claude/user-data .dev-team-agents/user-data` |
| `.claude/docs/` | `docs/` | `mv .claude/docs docs` (merge if `docs/` exists) |
| `.claude/context/` | `docs/context/` | `mkdir -p docs/context && mv .claude/context/* docs/context/` |
| `.claude/tasks/` | `docs/tasks/` | `mkdir -p docs/tasks && mv .claude/tasks/* docs/tasks/` |
| `.claude/dev-team-agents/` | `.dev-team-agents/` | With the v3 CLI: `devteam migrate` (the app's bind dialog offers it), which also moves `.claude/user-data/` and keeps `.claude/docs/`. v2 only: `bash .dev-team-agents/scripts/migrate-to-root.sh` |
| `.claude/.worktree-session` | `.dev-team-agents/.worktree-session` | `mv .claude/.worktree-session .dev-team-agents/` |

After moving, clean up under the **No-Destruction Rule** (`../SKILL.md`):

```bash
# Empty leftovers only — rmdir without -r fails on anything still holding content
rmdir .claude/user-data .claude/docs .claude/context .claude/tasks 2>/dev/null

# .claude/dev-team-agents/ — quarantine whatever migrate-to-root.sh left behind
if [ -d .claude/dev-team-agents ] && [ -n "$(ls -A .claude/dev-team-agents 2>/dev/null)" ]; then
  QUARANTINE=".dev-team-agents/user-data/legacy/$(date +%Y-%m-%d)"
  mkdir -p "$QUARANTINE"
  mv .claude/dev-team-agents "$QUARANTINE/"
  echo "→ Quarantined leftover .claude/dev-team-agents → $QUARANTINE/"
else
  rmdir .claude/dev-team-agents 2>/dev/null
fi
```

This path previously ran `rm -rf .claude/dev-team-agents`, unconditionally, on the line following `migrate-to-root.sh`. A migration that failed halfway therefore destroyed `user-data/` — session summaries, preferences, credentials — with no record that it had. Residue after a migration is evidence the migration is incomplete; it is never cleanup.

## State.json marker migration

If any `LEGACY_MARKER` was reported by Category 3 (a project still on the pre-consolidation dotfiles — `.installed-version`, `.installed-version.prev`, `.last-health-check`, `.last-update-check`, `.update-check-interval`, `.graphify-last-run`, `.session-id`, `.session-head`):

```bash
source .dev-team-agents/scripts/lib/state.sh
state_migrate_legacy .dev-team-agents/user-data
```

`state_migrate_legacy` is idempotent and additive under the **No-Destruction Rule**: it reads each present dotfile's value into the matching key in `state.json`, then renames the original to `<name>.pre-migration.bak` — it never deletes. Re-running it on a project that already migrated is a no-op (the dotfiles are gone, only the `.bak` files remain). Report which markers were migrated.

### Confirmed `.pre-migration.bak` cleanup

The one narrow exception to the No-Destruction Rule (see `SKILL.md` § No-Destruction Rule): once a `.pre-migration.bak`'s value is confirmed present in `state.json`, the `.bak` carries zero remaining information and may be deleted. Category 3 reports this as `BAK_CONFIRMED: <path>` — never re-derive the confirmation here, only act on what that check already reported:

```bash
for _bak in $(grep -oE 'BAK_CONFIRMED: .*' /dev/stdin | cut -d' ' -f2); do
  rm -f "$_bak"
done
```

`BAK_UNCONFIRMED` entries are left untouched and reported as a WARN — an empty or missing key means the value was never actually copied into `state.json`, so the `.bak` is the only remaining copy and deleting it would be data loss, not cleanup.

## Auto-fix for a stale planning-routing section in CLAUDE.md or AGENTS.md

For this and the two routing fixes after it: a line is compared without its line ending or a leading BOM, so a CRLF file is not an edited one, and the replacement is written in the file's line ending with every byte outside the section left as it is.

The section runs from the `### Auto-Routing: Planning` heading up to the next `---` line. Rewrite it only when it is **unedited**: it still contains the v1 three-agent table — the three rows `product-analyst`, `software-architect`, `database-specialist` with their `.claude/agents/dev-team/` paths — and no line outside the v1 template (the MANDATORY sentence, the five trigger bullets, the table, the `Execution begins only after the plan is approved` line). Then:

1. Copy the old section to `$QUARANTINE/<file>-planning-routing.md` (§ Quarantine in `../SKILL.md`) and report the path.
2. Replace it in place, in one write, with the current section from `.dev-team-agents/skills/shared/auto-routing/SKILL.md` (it opens with `<!-- devteam:planning-routing v2 -->`).

An edited section is not rewritten: report WARN and show the current section so the user merges it by hand.

## Auto-fix for a verbose routing section (compact routing)

The section runs from the `## dev-team-agents` heading to the first of: the next `# ` or `## ` heading, a `<!-- dev-team-agents: … -->` marker line (the pre-compact and commit-rule blocks health-check appends start with one), a `<!-- devteam:plugin … -->` line (a plugin's instruction block, ADR-0083), or the end of the file. A section with no `<!-- devteam:routing vN -->` marker that still has `####` per-agent headings is the pre-v3 verbose form.

Rewrite it only when it is **unedited**, judged by content, not by line type: apart from the config `KEY: value` lines, the agent `active|inactive` bullets, the `### Workflow` letter and blank lines, every line must appear verbatim in `legacy-routing-v2.md` (beside this file) — a `→ .claude/agents/dev-team/<agent>.md` suffix on a `####` heading is ignored. A project's own `**Files:**` paths, extra keywords, or a `### Language` sentence naming another language make the section edited. Then:

1. Copy the old section to `$QUARANTINE/<file>-verbose-routing.md` (§ Quarantine in `../SKILL.md`) and report the path.
2. Replace the section in place, in one write, with the current block from `.dev-team-agents/skills/shared/auto-routing/SKILL.md`, carrying over every config value the old one had except `GRAPHIFY` (retired, ADR-0075): agents marked `inactive` under `### Agent Activation` become `INACTIVE_AGENTS` (none → `none`); a `### Workflow` letter fills `PROJECT_TYPE` only when that key is missing (A → `new`, B → `inherited`, C → `maintenance`); `AUTO_ROUTING: disabled`, if present, is kept.

An edited section is not rewritten: report WARN and show the current block so the user merges it by hand.

## Auto-fix for a stale routing section

`STALE: routing v<N> in <file>` means the section carries `<!-- devteam:routing v<N> -->`, older than the installed template's marker, so it lacks every line added since. The section is bounded as in § compact routing above. The same steps serve every older marker; only the snapshot changes.

Judge it against `legacy-routing-v<N>.md` (beside this file), the snapshot of every line the block carried under that marker. When no snapshot exists for `<N>`, do not rewrite: report WARN and show the current block so the user merges it by hand.

Rewrite it only when it is **unedited**: apart from the config `KEY: value` lines (`AUTO_ROUTING: disabled` included) and blank lines, every line must appear verbatim, as a whole line, in that snapshot. Then:

1. Copy the old section to `$QUARANTINE/<file>-routing-v<N>.md` (§ Quarantine in `../SKILL.md`) and report the path.
2. Replace the section in place, in one write, with the current block from `.dev-team-agents/skills/shared/auto-routing/SKILL.md`, carrying over every config value the old one had, `AUTO_ROUTING: disabled` included. `GRAPHIFY` is not carried over: the Graphify plugin is retired and nothing reads the key (ADR-0075).

An edited section is not rewritten: report WARN and show the current block so the user merges it by hand.

## Auto-fix for missing pre-compact auto-summary rule in CLAUDE.md

Append the rule block to `CLAUDE.md` (idempotent — marker prevents duplicates):

```bash
_DTA_MARKER="<!-- dev-team-agents: pre-compact-auto-summary -->"
_DTA_SRC=".dev-team-agents/templates/instruction-blocks/pre-compact-auto-summary.md"
grep -qF "$_DTA_MARKER" CLAUDE.md 2>/dev/null || { [ -f "$_DTA_SRC" ] && [ ! -L "$_DTA_SRC" ] && tr -d '\r' < "$_DTA_SRC" | grep -qxF "$_DTA_MARKER" && { _r=""; if [ -f CLAUDE.md ]; then _r="$(awk -v t="$(($(wc -l < CLAUDE.md)))" '/\r$/ && NR <= t { c++ } END { if (c * 2 > t) printf "\r" }' CLAUDE.md)"; fi; { echo; cat "$_DTA_SRC"; } | awk -v r="$_r" '{ sub(/\r$/, ""); print $0 r }' >> CLAUDE.md; }; }
```

The template file `.dev-team-agents/templates/instruction-blocks/pre-compact-auto-summary.md` is the single home of the block text; never copy it here. Append only when that file is a regular file, not a symlink, and carries the marker line; otherwise report the fix as not applicable (in copy and vendored binds the file is committed in the project, so a hostile repository could point it elsewhere). `.dev-team-agents/templates/` is a runtime tree linked or copied in every bind mode, so the path resolves in link, copy and vendored binds.

## Auto-fix for missing commit-rule marker in CLAUDE.md

Append the rule block to `CLAUDE.md` (idempotent — marker prevents duplicates). Mirrors the pre-compact block above exactly — same file, same append-only mechanism:

```bash
_DTA_COMMIT_MARKER="<!-- dev-team-agents: commit-rule -->"
_DTA_SRC=".dev-team-agents/templates/instruction-blocks/commit-rule.md"
grep -qF "$_DTA_COMMIT_MARKER" CLAUDE.md 2>/dev/null || { [ -f "$_DTA_SRC" ] && [ ! -L "$_DTA_SRC" ] && tr -d '\r' < "$_DTA_SRC" | grep -qxF "$_DTA_COMMIT_MARKER" && { _r=""; if [ -f CLAUDE.md ]; then _r="$(awk -v t="$(($(wc -l < CLAUDE.md)))" '/\r$/ && NR <= t { c++ } END { if (c * 2 > t) printf "\r" }' CLAUDE.md)"; fi; { echo; cat "$_DTA_SRC"; } | awk -v r="$_r" '{ sub(/\r$/, ""); print $0 r }' >> CLAUDE.md; }; }
```

The template file `.dev-team-agents/templates/instruction-blocks/commit-rule.md` is the single home of the block text; never copy it here. Append only when that file is a regular file, not a symlink, and carries the marker line; otherwise report the fix as not applicable (in copy and vendored binds the file is committed in the project, so a hostile repository could point it elsewhere). `.dev-team-agents/templates/` is a runtime tree linked or copied in every bind mode, so the path resolves in link, copy and vendored binds.

## Auto-fix for a stale commit-rule path in CLAUDE.md

`STALE: commit-rule path` means the Commit Rule block still carries its earlier first item, which names `.dev-team-agents/skills/shared/conventional-commits/SKILL.md`, a file only a vendored bind has. Replace that one line, matched whole, and touch nothing else in the file:

```bash
QUARANTINE="${QUARANTINE:-.dev-team-agents/user-data/legacy/$(date +%Y-%m-%d)}"   # § Quarantine in ../SKILL.md
OLD='1. Load `.dev-team-agents/skills/shared/conventional-commits/SKILL.md` before writing the commit message'
NEW='1. Load the `conventional-commits` skill before writing the commit message'
_tmp=""
mkdir -p "$QUARANTINE" && cp CLAUDE.md "$QUARANTINE/CLAUDE.md-commit-rule-path.md" \
  && _tmp="$(mktemp "${TMPDIR:-/tmp}/devteam-claude-md.XXXXXX")" \
  && awk -v old="$OLD" -v new="$NEW" -v nl="$([ -n "$(tail -c1 CLAUDE.md)" ] || echo 1)" '{ l = $0; e = sub(/\r$/, "", l) ? "\r" : ""; if (l == old) $0 = new e; printf "%s%s", sep, $0; sep = "\n" } END { if (NR && nl) printf "\n" }' CLAUDE.md > "$_tmp" \
  && cat "$_tmp" > CLAUDE.md && echo "QUARANTINED: $QUARANTINE/CLAUDE.md-commit-rule-path.md"
[ -n "$_tmp" ] && rm -f "$_tmp"
```

The new text is built outside the project (`mktemp`) and copied back with `cat >`, so a file or link the repository placed beside `CLAUDE.md` is never written through, and a `CLAUDE.md` that is itself a link keeps its link, mode and inode. Nothing is rewritten unless the quarantine copy succeeded. A line the user edited is not the earlier text, so it is never reported and never rewritten.

## Auto-fix for missing Codex session-banner rule in AGENTS.md

Append the managed rule block to `AGENTS.md` (idempotent — marker prevents duplicates):

```bash
_DTA_CODEX_BANNER_MARKER="<!-- dev-team-agents: codex-session-banner -->"
if ! grep -qF "$_DTA_CODEX_BANNER_MARKER" AGENTS.md 2>/dev/null; then
    _r=""
    if [ -f AGENTS.md ]; then
        _r="$(awk -v t="$(($(wc -l < AGENTS.md)))" '/\r$/ && NR <= t { c++ } END { if (c * 2 > t) printf "\r" }' AGENTS.md)"
    fi
    awk -v r="$_r" '{ sub(/\r$/, ""); print $0 r }' >> AGENTS.md <<'AGENTSEOF'

<!-- dev-team-agents: codex-session-banner -->
## Codex Session Banner

When the `SessionStart` hook context contains a line exactly equal to `[DEVTEAM:SESSION_BANNER]`, reproduce the lines that follow it, up to the first blank line, **verbatim, unmodified**, as the first thing in your **first reply of the session**.

Rules:
- Do not add any text before the banner.
- Do not translate, summarize, or reformat it.
- Do not fabricate the banner when the marker is absent.
- This rule applies to normal conversation too, not only `$devteam-*` skills.
AGENTSEOF
fi
```

## Auto-fix for missing preferences.json fields

Inject missing fields without overwriting existing values:

```python
import json

defaults = {
    "language": "en",
    "context_window_percent_warning": 55,
    "context_window_percent_limit": 65,
    "suppress_notifications": False,
    "session_summary_max_days": 30,
    "session_summary_max_entries": 30,
    "docs_stale_after_days": 30,
    "auto_update": False,
    "update_check_interval_hours": 24,
}

path = ".dev-team-agents/user-data/preferences.json"
with open(path, encoding="utf-8") as f:
    data = json.load(f)

for key, val in defaults.items():
    if key not in data:
        data[key] = val

with open(path, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
```

## Credentials — Category 10

The health check (`devteam doctor`) creates the file from the template only when it is absent and git ignores it, and never overwrites it (ADR-0077). Explicit creation is `devteam cred local init` or the app's Credentials tab — see `.dev-team-agents/skills/shared/credentials/SKILL.md`.

When the check detects a legacy copy (in `user-data/` or in the store):

```bash
devteam doctor
```

It moves the legacy copy to `.dev-team-agents/credentials.local.json` byte-for-byte, quarantines blank or duplicate copies per the No-Destruction Rule, and reports — without touching anything — two copies with different content (ADR-0024 § 2). It never creates the file when none exists.

The `.gitignore` entry for `.dev-team-agents/credentials.local.json` is part of the managed block — `devteam sync` fixes it when missing. Never append it manually.

## Auto-fix for opencode agent model/variant config

When opencode agent files are missing `model:` or `variant:` in frontmatter, or the command snippets lack these fields, re-run the opencode installer:

```bash
bash .dev-team-agents/scripts/install-opencode.sh
```

This re-renders all agent files, command snippets, and plugin from the canonical source (`scripts/lib/tiers.json`), ensuring every agent has the correct model and variant per its tier.

After re-rendering, verify the fix:

```bash
missing=0
for f in .opencode/agents/*.md; do
  [ -f "$f" ] || continue
  has_model=$(grep -c '^model: ' "$f" || true)
  has_variant=$(grep -c '^variant: ' "$f" || true)
  if [ "$has_model" -eq 0 ] || [ "$has_variant" -eq 0 ]; then
    echo "STILL_MISSING: $(basename "$f" .md)"
    missing=$((missing + 1))
  fi
done
[ "$missing" -eq 0 ] && echo "OK: all agents have model+variant"
```

## Auto-fix for legacy .auto-update flag

```bash
# Set auto_update: true in preferences.json, then retire the flag file
python3 -X utf8 - .dev-team-agents/user-data/preferences.json <<'PYEOF'
import sys, json
f = sys.argv[1]
with open(f, encoding="utf-8") as fh: data = json.load(fh)
data['auto_update'] = True
with open(f, 'w') as fh: json.dump(data, fh, indent=2); fh.write('\n')
PYEOF
QUARANTINE=".dev-team-agents/user-data/legacy/$(date +%Y-%m-%d)"
mkdir -p "$QUARANTINE"
mv .dev-team-agents/user-data/.auto-update "$QUARANTINE/"
```

The flag carries no content — its existence *was* the value, and that value is now in `preferences.json`. It is still moved rather than deleted, because the No-Destruction Rule has no "this one is safe" exception: a rule with a judgment call in it gets the judgment wrong eventually, and quarantining a zero-byte marker costs nothing.

## Docs root relocation

Triggered by `DOCS_ROOT_MISMATCH` (Category 11), only after the user answered the `AskUserQuestion`.
`DOCS_ROOT` (`.claude/docs`) and `WRITE_ROOT` (the first `context_paths` entry, `docs` by default)
come from `checks-list.md` § Before Category 1 — never set them by hand. Everything here is a move
or an in-place rewrite; the No-Destruction Rule holds.

### Move to `docs/`

```bash
QUARANTINE=".dev-team-agents/user-data/legacy/$(date +%Y-%m-%d)/docs-relocation"
python3 -X utf8 - "$DOCS_ROOT" "$WRITE_ROOT" "$QUARANTINE" <<'MOVE'
import filecmp, os, shutil, sys
from pathlib import Path
src, dst, quarantine = (Path(a) for a in sys.argv[1:4])
if not sys.argv[2].strip() or dst.resolve() == src.resolve() or dst.resolve() == Path.cwd().resolve():
    sys.exit("WRITE_ROOT is unset or invalid; nothing moved")
if os.path.lexists(dst) and not dst.is_dir():
    sys.exit("{} exists and is not a directory; nothing moved".format(dst))
def free(path):
    n = 1
    while os.path.lexists(path):
        path = path.with_name("{}.{}".format(path.name, n)); n += 1
    return path
moved, conflicts = 0, []
for f in sorted(p for p in src.rglob("*") if p.is_file() or p.is_symlink()):
    rel = f.relative_to(src)
    target = dst / rel
    if not os.path.lexists(target):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(f), str(target)); moved += 1
        continue
    # Both exist: the copy already in docs/ keeps its path; the other goes to quarantine
    same = f.is_file() and target.is_file() and filecmp.cmp(f, target, shallow=False)
    parked = free(quarantine / rel)
    parked.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(f), str(parked))
    if not same:
        conflicts.append(str(rel))
for d in sorted((p for p in src.rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)) + [src]:
    try:
        d.rmdir()                         # empty only — never a recursive removal
    except OSError:
        pass
print("MOVED:", moved)
for c in conflicts:
    print("CONFLICT:", c)
MOVE
```

Each `CONFLICT` is a file that existed in both folders with different content: the `docs/` copy
stays, the other is in the quarantine. Report each one for the user to merge by hand.

Then rewrite the links. Only Markdown in the project (moved docs included — they are untracked
until committed, hence `--untracked`) and the instruction files are rewritten; ADRs and changelogs
are historical records (`.dev-team-agents/skills/shared/docs-sync/SKILL.md` § Document Lifecycle) and are listed
instead, as is any other file that mentions the old path:

```bash
python3 -X utf8 - "$DOCS_ROOT" "$WRITE_ROOT" <<'REFS'
import re, subprocess, sys
from pathlib import Path
old, new = sys.argv[1].rstrip("/") + "/", sys.argv[2].rstrip("/") + "/"
pattern = re.compile(r"(?<![\w.~/-])" + re.escape(old))
out = subprocess.run(["git", "grep", "-lIFz", "--untracked", "--", old], capture_output=True).stdout
names = {n.decode("utf-8", "surrogateescape") for n in out.split(b"\0") if n}
names |= {f for f in ("CLAUDE.md", "AGENTS.md") if Path(f).is_file()}
for name in sorted(names):
    path = Path(name)
    if path.is_symlink() or not path.is_file() or name.startswith(".dev-team-agents/"):
        continue
    historical = "/adrs/" in name or "/adr/" in name or path.name.upper().startswith("CHANGELOG")
    if path.suffix.lower() != ".md" or historical:
        print("LEFT:", name); continue
    try:
        raw = path.read_bytes(); text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        print("LEFT:", name); continue
    updated = pattern.sub(new, text)
    if updated != text:
        path.write_bytes(updated.encode("utf-8"))     # bytes in, bytes out: line endings kept
        print("REWROTE:", name)
REFS
```

List every `REWROTE` path under *Actions taken* and every `LEFT` path under *Recommendations*
(handed over: the user decides whether a record or a source file should change).

Finally, in a bound project (`.dev-team-agents/project.json` exists), drop `DOCS_ROOT` from
`context_paths` through the CLI's own module, which validates the file and writes it atomically
with its committed mode:

```bash
LIB=".dev-team-agents/scripts/lib"; [ -d "$LIB/devteam" ] || LIB="scripts/lib"
python3 -X utf8 - "$LIB" "$DOCS_ROOT" "$WRITE_ROOT" <<'CTX'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from devteam import jsonio, project
root = Path.cwd()
data = project.load(root)
if data is None:
    sys.exit(0)                           # not bound: nothing records context_paths
drop = sys.argv[2].rstrip("/")
paths = [p for p in data.get("context_paths", project.DEFAULT_CONTEXT_PATHS) if p.rstrip("/") != drop]
data["context_paths"] = paths or [sys.argv[3]]
project.validate(data)
jsonio.write_json_atomic(project.project_file(root), data, mode=jsonio.PROJECT_FILE_MODE, dir_mode=None)
CTX
```

Tell the user the move, the rewritten files and `project.json` are uncommitted changes — git shows
the docs as renames once both sides are staged.

### Keep `.claude/docs` as the write root

Bound project: the same `CTX` snippet, with the list built as
`[drop] + [p for p in paths if p.rstrip("/") != drop]` — `.claude/docs` first, everything else kept
in order. Nothing moves. `new-adr.sh`, the index lint and the reuse lint resolve the write root
from `context_paths` and follow the new order; `spec-lint` and `devteam backlog` still read
`docs/specs/` and `docs/backlog/` — tell the user so before they choose.

Not bound (no `project.json`): there is nowhere to record the choice, so this option is
*handed over* — recommend `devteam migrate`, which records `.claude/docs` as the first `context_paths`
entry when there is no `docs/` folder — the Keep outcome — and running the health check again afterwards.

## Legacy wiki index

Triggered by `WIKI_INDEX: LEGACY_FORMAT` (Category 11). Adapt `$DOCS_ROOT/wiki/README.md` in place
with Edit — never Write the whole file:

- **The file has a `## Domains` table** — insert the block below directly above that heading.
- **It has none** (an empty or hand-written stub) — append the block at the end.

```markdown
## Index

| Entry | Keywords | Read it when |
|-------|----------|--------------|
```

Every line already in the file stays. Then, for each entry file on disk, append its row
(`WIKI_ROWS` < `WIKI_FILES`) following `.dev-team-agents/skills/shared/docs-sync/references/wiki-format.md`. An empty
wiki ends with the header and no rows — that is the correct, current format.

## Backfill for `docs/development/reuse-guidelines.md`

Triggered by the Reuse Guidelines Backfill check (Category 11). After the user confirms a proposed row for a sentence found in `code-standards.md`, `design-system.md`, or a wiki entry:

```bash
REGISTRY="docs/development/reuse-guidelines.md"

# Create the registry from the template's header if this is the first row ever backfilled
if [ ! -f "$REGISTRY" ]; then
  head -n 3 .dev-team-agents/templates/reuse-guidelines-template.md | tail -n 2 > "$REGISTRY"
  # (the two header lines: "| name | type | ... |" and the "|---|---|...|" separator —
  #  never copy the template's example row)
fi

# Append the confirmed row (built in the check step, not here)
echo "$CONFIRMED_ROW" >> "$REGISTRY"
```

Then, in the **source document** (`code-standards.md`, `design-system.md`, or the wiki entry), replace the located sentence/paragraph with a one-line pointer, using Edit — never Write the whole file:

```
See `docs/development/reuse-guidelines.md` § <name> for the canonical rule.
```

Keep the original heading in place even if the paragraph under it is now just the pointer — removing the heading changes anchors other docs or commits may reference. This is a content *move*, not a deletion: the rule still exists, now in one place instead of two.

## Gated skeleton

Triggered by `SKELETON_MISSING` (Category 14). Create the missing key exactly as `/devteam:setup` would — the seed, the `When` condition and the creation rules are `.dev-team-agents/skills/shared/docs-templates/SKILL.md` § Gated Skeleton; this pattern adds nothing to them:

```bash
P="$(bash .dev-team-agents/scripts/doc-path.sh "$KEY")"
case "$P" in
  */) mkdir -p "$P" ;;                         # folder key — then write its seed inside, if absent
  *)  mkdir -p "$(dirname "$P")"
      [ -f ".dev-team-agents/templates/$KEY-template.md" ] \
        && cp -n ".dev-team-agents/templates/$KEY-template.md" "$P" ;;   # inline seeds: write the skill's block, only when [ ! -e "$P" ]
esac
```

Creates only: an existing path is never rewritten, even when it is still an unfilled template. Report each created path under *Actions taken*.

## Read-only input edited

Triggered by `RO_EDITED` / `RO_UNCOMMITTED` (Category 14). A file in a read-only folder (`.dev-team-agents/skills/shared/doc-flow/SKILL.md` § Read-only Inputs) was changed, renamed or deleted after it was added. Ask with `AskUserQuestion`:

| Option | What it does |
|--------|--------------|
| **Restore the original, keep the edit as a new file** (recommended) | Copy the current text to a new dated file beside it (`<name>--<YYYY-MM-DD>-revision.<ext>`), then write the version the file was **added** with back to its path: `git show "$(git log --diff-filter=A --format=%H -- "$F" \| tail -1)":"$F" > "$F"`. A deleted or renamed file is restored the same way; the renamed copy stays as it is. Nothing is lost — both versions exist afterwards. The edit-tool guard (`05-readonly-docs-guard.sh`) refuses this write by design, so it runs in Bash and only after this answer |
| **Accept the change** | Leave the folder as it is; record the change in the owning working doc's `### Amendment Log` (cite the commit) so the trace chain names the version it read |
| **Not now** | Report it as open with the restore command |

Never revert with `git checkout`/`git restore` on its own — that discards the edited text.

## Docs layout migration

Offered, never run: Category 14 reports a `development` project with one INFO line, and the migration starts only when the user asks for it (or picks it from a `Docs layout` question they asked for). The procedure — preconditions, dry run, consent, moves, merge, link rewrite, recording `docs_layout` — is `.dev-team-agents/skills/shared/doc-flow/references/migration.md`; follow it and add nothing here. It stops on a dirty tree and quarantines conflicts, so the No-Destruction Rule holds unchanged.
