# User Preferences

Reference for `.dev-team-agents/user-data/preferences.json`, including defaults, behavior, and how worktree isolation is configured.

---

## Index

- [Summary](#summary)
- [File Location](#file-location)
- [Default Schema](#default-schema)
- [Preference Reference](#preference-reference)
- [Worktree Isolation](#worktree-isolation)
- [Notification and Context Controls](#notification-and-context-controls)
- [Consent-Driven Settings](#consent-driven-settings)
- [Language Policy](#language-policy)
- [Related Documents](#related-documents)

---

## Summary

`preferences.json` is the user-owned runtime configuration file for Dev Team Agents. It controls conversation language, notification thresholds, update behavior, worktree defaults, and other local execution preferences.

The file is not meant to be committed and is preserved across updates.

---

## File Location

```text
.dev-team-agents/user-data/preferences.json
```

That path applies to a v2 install that is not bound yet. **In a project bound with `devteam bind`**,
preferences cascade defaults → global → project, the project layer lives in the store, and agents read
the generated `.dev-team-agents/resolved/preferences.json`. Change a value with
`devteam prefs set <key> <value> --scope project` or from the desktop app's project settings. `bind`
imports an existing `user-data/preferences.json` into the project layer and moves the file to the
store's quarantine.

Canonical defaults are defined in:

```text
scripts/lib/preferences-defaults.json
```

---

## Default Schema

```json
{
  "language": "pt-BR",
  "context_window_percent_warning": 55,
  "context_window_percent_limit": 65,
  "suppress_notifications": false,
  "session_summary_max_days": 30,
  "session_summary_max_entries": 30,
  "docs_stale_after_days": 30,
  "auto_update": true,
  "update_check_interval_hours": 24,
  "model_max_tokens": 0,
  "session_no_commit_turns": 8,
  "telemetry": true,
  "worktree_active": false,
  "worktree_base_branch": null,
  "worktree_commit_action": "ask",
  "auto_learn_before_commit": true,
  "worktree_path": ".worktrees",
  "worktree_docker_isolate": true,
  "sprint_execution_strategy": "native-forks",
  "sprint_max_parallel": 3,
  "sprint_progress_mode": "quiet",
  "qa_browser": null,
  "review_gate_mode": "auto",
  "ci_cd_detected": null,
  "recall_active": true,
  "check_active": true,
  "repair_hints_active": true,
  "branch_overlap_active": true,
  "orchestrator_default": true
}
```

---

## Preference Reference

| Key | Default | Type | What it controls |
|-----|---------|------|------------------|
| `language` | `"pt-BR"` | string | Language used when agents talk directly to the user |
| `context_window_percent_warning` | `55` | number | Threshold for warning notifications about context usage |
| `context_window_percent_limit` | `65` | number | Threshold for critical notifications about context usage |
| `suppress_notifications` | `false` | bool or array | Notification suppression policy |
| `session_summary_max_days` | `30` | number | Retention window for session-summary entries |
| `session_summary_max_entries` | `30` | number | Maximum number of retained summary entries |
| `docs_stale_after_days` | `30` | number | Staleness threshold for maintained project docs |
| `auto_update` | `true` | bool | Whether update checks may auto-apply updates. No effect in a bound project (one with `.dev-team-agents/project.json`): the check notifies either way; run `devteam update` |
| `update_check_interval_hours` | `24` | number | Delay between update checks |
| `model_max_tokens` | `0` | number | Context window size for warning calculations. `0` (or empty) = auto: the window of the model that runs, from the provider or the built-in catalog. A positive number pins it |
| `session_no_commit_turns` | `8` | number | Turns before warning about long dirty sessions with no commit |
| `telemetry` | `true` | bool | Anonymous telemetry opt-in flag |
| `worktree_active` | `false` | bool | Whether coding tasks default to isolated git worktrees |
| `worktree_base_branch` | `null` | string or null | Preferred base branch for new worktrees |
| `worktree_commit_action` | `"ask"` | string | Default `/devteam:commit` behavior inside an active worktree |
| `auto_learn_before_commit` | `true` | bool | Silently run `/devteam:learn` before every `/devteam:commit`, no approval asked (`false` = skip by default) |
| `worktree_path` | `".worktrees"` | string | Root directory where worktrees are created |
| `worktree_docker_isolate` | `true` | bool | Whether Docker Compose should be isolated per worktree |
| `sprint_execution_strategy` | `"native-forks"` | string | Default for requests that select several sprints (`/devteam:sprint <scope> --all`, several numbers, or plain language). `native-forks` runs one session fork per sprint, and asks once before the first fork while forks cannot yet run on Autopilot. `worktree` keeps the current `--all` behavior. A single sprint runs in the session unless `--orchestrate` asks for a fork. Neither value starts an unattended run or authorizes a merge |
| `sprint_max_parallel` | `3` | number | Maximum ready, non-conflicting sprints that native orchestration may run at once (`1`–`16`) |
| `sprint_progress_mode` | `"quiet"` | string | Whether native orchestration keeps routine progress quiet or reports it verbosely in root chat |
| `qa_browser` | `null` | string or null | Preferred browser when the in-app browser is unavailable — QA browser testing and the visual check after UI work |
| `review_gate_mode` | `"auto"` | string | What happens when work that changed code finishes: `ask` shows the review chooser, `auto` also makes `/devteam:sprint` apply task findings without asking and runs the recommended review without asking, `skip` goes straight to the commit/PR hand-off |
| `ci_cd_detected` | `null` | bool or null | Cached CI/CD detection state |
| `recall_active` | `true` | bool | Per-prompt recall pointers from the ADR, wiki and reuse retrieval indexes (ADR-0048) |
| `check_active` | `true` | bool | The `devteam check` pre-flight that compares the branch diff with base-branch decisions in `/devteam:pr` and `/devteam:push` (ADR-0049) |
| `repair_hints_active` | `true` | bool | Repair hints surfaced from the machine-local repair ledger after repeated command failures (ADR-0051) |
| `branch_overlap_active` | `true` | bool | Warnings about overlapping edits on teammates' unmerged branches (ADR-0052) |
| `orchestrator_default` | `true` | bool | Make the `orchestrator` persona the session default on Claude Code (ADR-0062) |

---

## Worktree Isolation

Worktree behavior is driven primarily by five preferences:

| Key | Default | Effect |
|-----|---------|--------|
| `worktree_active` | `false` | When `true`, create a worktree per coding task without prompting on modern installs |
| `worktree_base_branch` | `null` | Use a fixed base branch or auto-detect the repository default |
| `worktree_commit_action` | `"ask"` | Control whether commit flow stops to ask, rebases, finalizes, or only commits |
| `auto_learn_before_commit` | `true` | Run `/devteam:learn` silently before each commit — its docs are committed with the work; `false` skips it by default |
| `worktree_path` | `".worktrees"` | Choose where generated worktrees live |
| `worktree_docker_isolate` | `true` | Namespace Docker Compose resources per worktree when Docker is in use |

### Sprint orchestration

| Key | Default | Effect |
|-----|---------|--------|
| `sprint_execution_strategy` | `"native-forks"` | Default for requests that select several sprints (`/devteam:sprint <scope> --all`, several numbers, or plain language). `native-forks` runs one session fork per sprint, and asks once before the first fork while forks cannot yet run on Autopilot. `worktree` keeps the current `--all` behavior. A single sprint runs in the session unless `--orchestrate` asks for a fork. Neither value starts an unattended run or authorizes a merge |
| `sprint_max_parallel` | `3` | Cap concurrently running ready sprints; real host and resource capacity may lower it |
| `sprint_progress_mode` | `"quiet"` | Keep routine progress in native views, or use `"verbose"` to also show routine root-chat updates |

These values are never execution authority. A user must still explicitly start an orchestration and
choose its scoped authorization. They do not arm Autopilot, admit a child conversation, approve a
merge, push, PR or deployment.

### Context delivery

| Key | Default | Effect |
|-----|---------|--------|
| `recall_active` | `true` | Per-prompt recall pointers from the ADR, wiki and reuse retrieval indexes (ADR-0048); always on — a stored `false` is ignored (ADR-0048, amended 2026-11-29) |
| `check_active` | `true` | The `devteam check` pre-flight that compares the branch diff with base-branch decisions in `/devteam:pr` and `/devteam:push` (ADR-0049); `false` turns it off |
| `repair_hints_active` | `true` | Repair hints surfaced from the machine-local repair ledger after repeated command failures (ADR-0051); `false` turns it off |
| `branch_overlap_active` | `true` | Warnings about overlapping edits on teammates' unmerged branches (ADR-0052); `false` turns it off |
| `orchestrator_default` | `true` | `true` writes `"agent": "orchestrator"` into `.claude/settings.local.json` (git-ignored, so it stays yours) on `devteam bind`/`sync`, only when `agent` is absent there; `false` removes it only while it still holds that value. opencode and Codex have no default: use `/devteam:orchestrate` (or opencode's agent switcher) |

### Decision cascade

Coding agents resolve isolation in this order:

1. `.dev-team-agents/.worktree-session`
2. `preferences.json`
3. Ask once only on legacy installs that lack the preference key

### Session override

`.dev-team-agents/.worktree-session` is a per-session override shared by all agents in the task. It prevents multi-agent flows from asking or deciding differently inside the same task.

### Docker isolation

When `worktree_docker_isolate` is `true` and the project uses Docker Compose, agents can create a task-specific isolated stack. Containers, networks, and volumes are namespaced so the main stack is untouched.

### Finalization

When a task is finalized, the agent rebases onto the base branch, resolves conflicts if needed, merges, and then tears down only the isolated worktree and its isolated Docker resources.

---

## Notification and Context Controls

These settings affect runtime warnings and local noise level:

| Concern | Keys |
|---------|------|
| Context usage thresholds | `context_window_percent_warning`, `context_window_percent_limit`, `model_max_tokens` |
| Notification suppression | `suppress_notifications` |
| Dirty-session reminder | `session_no_commit_turns` |
| Maintained docs staleness | `docs_stale_after_days` |

`suppress_notifications` accepts:

- `false` to allow all notifications
- `true` to suppress all notifications
- arrays such as `["info"]` or `["warning", "critical"]` to suppress selected levels

---

## Consent-Driven Settings

Three keys are treated as explicit consent settings:

| Key | Meaning |
|-----|---------|
| `telemetry` | Anonymous usage reporting |
| `auto_update` | Automatic update application (v2 installs); no effect in a bound project, where a click on the update notice opens the app's update banner (`devteam update`) |
| `branch_overlap_active` | Periodic fetch to warn about overlapping edits on teammates' branches |

They are special because missing values are treated conservatively on existing installs. In practice, absent consent is read as disabled until the user explicitly records a choice. Exception: in a v3 project (global store), `branch_overlap_active` resolves to `true` unless you set it — turn it off with `devteam prefs set branch_overlap_active false --scope project`.

---

## Language Policy

The language rules are split by output type:

| Output type | Policy |
|-------------|--------|
| Conversation with the user | Use `language` |
| Generated docs, ADRs, changelogs, code comments | Always English |

That separation keeps repository artifacts stable while still letting sessions happen in the user's preferred language.

When `language` is not English, the session banner states it as an instruction, and a `UserPromptSubmit` hook restates it on **every prompt** (a `[DEVTEAM:LANGUAGE]` line), so a long session does not drift to English after an English commit or session summary. Claude Code and Codex receive the line as prompt context; on opencode the plugin adds it to the system prompt. With `language: en` nothing is added.

---

## Related Documents

- [README](../README.md)
- [Harness Architecture](harness.md)
- [Installation Options](installation.md)
- [Credentials Reference](credentials.local.md)
