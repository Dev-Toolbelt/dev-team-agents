---
spec: autopilot-readiness-settings.md
---

## Contract — Auto Pilot readiness settings

### Interfaces

**`KeepAwakeState`** in `app/src/shared/api.ts`

- `active: boolean` is the state confirmed by Electron.
- `supported: boolean` is true on macOS and Windows and false elsewhere.
- `platform: 'darwin' | 'win32' | 'other'` selects the operating-system guidance in the renderer.

**IPC `devteam:keep-awake-state`**

- Request has no payload.
- Response is `KeepAwakeState`.
- The handler derives `active` from the current blocker identifier and `powerSaveBlocker.isStarted()`.

**IPC `devteam:set-keep-awake`**

- Request is `{ enabled: boolean }`.
- Response is `KeepAwakeAnswer`, either `{ ok: true; state: KeepAwakeState }` or `{ ok: false; message: string; state: KeepAwakeState | null }`.
- A non-boolean payload is refused without changing the blocker.
- Enabling is idempotent. At most one `prevent-app-suspension` blocker is owned by the app.
- Disabling stops the owned blocker when Electron still reports it started, clears the identifier, and returns the confirmed state.
- A start or stop failure returns the stable `keep_awake_failed` message code and the last state Electron can confirm. When Electron cannot confirm a state, `state` is `null` so the renderer can translate the code and show Retry instead of claiming the blocker is inactive.

**Preload surface**

- `window.devteam.keepAwakeState(): Promise<KeepAwakeState>`
- `window.devteam.setKeepAwake(enabled: boolean): Promise<KeepAwakeAnswer>`
- No generic Electron or shell capability is exposed.

**Lifecycle**

- The blocker belongs to the main process and survives navigation, window hiding and close-to-tray behavior.
- Cleanup runs only when the application is actually quitting, including `will-quit`. A cancelled `before-quit` does not clear an active request.
- The blocker identifier is never persisted. Every process launch starts inactive.

**Provider guide data**

| Provider | Start command | Preparation shown by the app |
|---|---|---|
| OpenAI Codex | `$devteam-autopilot start` | Trust the project hooks with `/hooks`, set `approval_policy = "never"`, and keep sandbox access limited to the approved worktree and required commands. |
| Claude Code | `/devteam:autopilot start` | Use permission mode `acceptEdits` or `auto`; allow only commands required by the approved plan. |
| OpenCode | `/devteam:autopilot start` | Configure permissions for edits and the plan's commands using the installed version's permission format; confirm the dev-team plugin can re-prompt a stopped turn. |

The renderer copies only the command in the second column with `navigator.clipboard.writeText`, as
the onboarding flow does. It does not add a clipboard IPC operation. The snapshot also carries the
current platform so the renderer can choose the macOS or Windows note without direct Node access.

### Error Format

Keep-awake writes use the existing settings-answer convention. The main process returns one of the
stable message codes `keep_awake_invalid`, `keep_awake_unsupported`, or `keep_awake_failed`; the
renderer translates the code. An error contains no local path or Electron identifier. It includes
the state confirmed after the failed operation, or `state: null` when Electron could not confirm it.

### Dependency Order

1. Shared types, channels, and the main-process keep-awake owner
2. Trusted IPC registration and preload methods
3. Settings section and localized provider guide
4. Lifecycle, bridge, renderer, accessibility, and locale-parity tests

### Open Points

- none
