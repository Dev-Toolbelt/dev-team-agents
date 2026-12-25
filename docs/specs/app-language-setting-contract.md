---
spec: app-language-setting.md
---

## Contract — App language setting

Mechanism and rationale: ADR-0090. The project has no `api-contracts` or `data-model` doc; the IPC
types below are owned by `app/src/shared/api.ts` and the catalog types by `app/src/shared/i18n/`,
and the shapes are written out here in full.

### Interfaces

**Types** (`app/src/shared/i18n/`) — covers S1–S5, S8 — new
- `AppLanguageChoice = 'auto' | 'en' | 'pt-BR'` — what the user picked; `'auto'` is the default
- `UiLanguage = 'en' | 'pt-BR'` — what the interface is shown in
- `APP_LANGUAGE_ENABLED: boolean` — build-time constant, `false` until S13
- `resolveUiLanguage(choice: AppLanguageChoice, systemLanguages: readonly string[], enabled: boolean): UiLanguage`
  - `enabled === false` → `'en'`
  - `choice !== 'auto'` → `choice`
  - `choice === 'auto'` → `'pt-BR'` when `systemLanguages[0]` starts with `pt` (case-insensitive), else `'en'`
- `legacyAreaLanguage(state: AppLanguageState): UiLanguage` — the language the Account area and the
  agent catalog use: `state.resolved` when `state.enabled`, otherwise resolved as `'auto'` from
  `state.systemLanguage` (today's behaviour, S12)
- `createTranslator(language: UiLanguage): Translate`, where
  `Translate = (key: MessageKey, vars?: Readonly<Record<string, string | number>>) => string`
  - `{name}` placeholders are replaced from `vars`; an unknown placeholder is left as written
  - when `vars.count` is a number and `key.one` / `key.other` exist, the form is picked with `Intl.PluralRules(language)`
  - a key whose `pt-BR` text is absent or empty returns the `en` text (S9); the translator never returns `''` or the key
- Catalog area module: `export const en = {…} as const; export const ptBR: Record<keyof typeof en, string> = {…}`.
  Keys are prefixed with the area (`account.`, `menu.`, `tray.`, …) and are unique across areas

**`AppLanguageState`** (`app/src/shared/api.ts`) — covers S2–S5, S8, S10, S12 — new
- `choice: AppLanguageChoice` — the saved choice after normalisation (unusable → `'auto'`)
- `resolved: UiLanguage` — result of `resolveUiLanguage`
- `systemLanguage: string` — `app.getPreferredSystemLanguages()[0]`, or `''` when the list is empty
- `regionalLocale: string` — `app.getSystemLocale()`; consumed by `app-regional-formats`, never by the translator
- `enabled: boolean` — `APP_LANGUAGE_ENABLED`

**IPC `devteam:app-language`** (invoke, main window and About window) — covers S2, S7, S8 — new
- **Request**: none
- **Response**: `AppLanguageState`
- **Errors**: none; a missing, unreadable or malformed `settings.json` yields `choice: 'auto'`

**IPC `devteam:set-app-language`** (invoke, main window only) — covers S1, S5, S6, S7, S11 — new
- **Request**: `{ choice: AppLanguageChoice }`
- **Response**: `AppLanguageAnswer = { ok: true; state: AppLanguageState } | { ok: false; message: string }`
- **Errors**:
  - `ok: false` when `enabled === false` (selector hidden; nothing is written)
  - `ok: false` when `choice` is not one of the three values
  - `ok: false` when the file write fails; the in-memory state stays unchanged
- On success the main process sends `devteam:app-language-changed` before resolving the invoke

**Event `devteam:app-language-changed`** (main → every `BrowserWindow`, About included) — covers S6, S10 — new
- **Payload**: `AppLanguageState`
- Sent after every successful write, to each window that is not destroyed
- Renderers re-render from it in place: no reload, no remount of the route, so form state on screen survives (S6)

**Preload surface** — covers S1, S6 — new
- `window.devteam.appLanguage(): Promise<AppLanguageState>`
- `window.devteam.setAppLanguage(choice: AppLanguageChoice): Promise<AppLanguageAnswer>`
- `window.devteam.onAppLanguageChanged(listener: (state: AppLanguageState) => void): () => void` (returns the unsubscribe)
- The About preload (`app/src/preload/about.ts`) exposes `appLanguage` and `onAppLanguageChanged` only

**Renderer** — covers S6, S9, S10 — new
- Each renderer entry (`main.tsx`, `about/main.tsx`) awaits `appLanguage()` before its first render
- A context provider holds the state; `useT(): Translate` and `useAppLanguage(): AppLanguageState` read it
- `account/strings.ts`'s `currentTranslator()` / `currentLocale()` read `legacyAreaLanguage(state)` instead of `navigator.language`; the agent catalog picks the `agents.json` entry the same way

**Settings screen (app-level)** — covers S1, S11, S12 — amended 2026-12-04 (D-020)
- A navigation item "Settings" is a section in the `footer` group of `SECTIONS` in `app/src/renderer/navigation/sections.ts`, shown at the foot of the sidebar beside Runs and Account (ADR-0124). It opens an app-level Settings screen. It is reachable with no project open
- The item, the screen and its "App language" control render only when `enabled` is `true`; while it is `false` the menu is exactly as before (S12)
- The control is a select of the three `AppLanguageChoice` values. It saves on change through `setAppLanguage` (IPC unchanged); there is no save bar. An `ok: false` answer shows its `message` beside the control and puts the select back to `state.choice`
- The control is not a row of `FIELDS` in `app/src/renderer/preferences/schema.ts` and never writes through `devteam prefs`. It leaves the project Preferences tab: `app/src/renderer/screens/ProjectSettings.tsx` no longer renders `app/src/renderer/preferences/AppLanguageGroup.tsx`, and that component moves to the Settings screen or is replaced by it
- Help text, since the two controls are on different screens (S11): the App language help names Conversation language and says it is set in each project's Preferences; the Conversation language help (the `language` field in `schema.ts`) names App language and says it is set in Settings. Only that help text changes; the `language` field's key, values and storage do not

### Schema

`<userData>/settings.json`, where `userData` is `<appData>/dev-team-agents-app/` (set in
`app/src/main/index.ts` before `whenReady`; outside the CLI store, see
`docs/wiki/electron/userdata-collides-with-the-cli-store.md`). The `AppSettings` record in
`app/src/main/settings.ts` gains one field:

| Key in file | Field | Type | Default | Read rule | Write rule |
|---|---|---|---|---|---|
| `appLanguage` | `AppSettings.appLanguage` | `'auto' \| 'en' \| 'pt-BR'` | `'auto'` | Missing, non-string or unknown → `'auto'`; never sets `problem` (S8) | Read the current file, set the key, keep every other key as found, write through `replaceFile` |

No CLI command, `--json` field, store record or `MACHINE_LOCAL_RECORDS` entry is added. The agents'
`language` preference keeps its storage and meaning (S11).

### Error Format

The app's existing answer shape for settings writes: `{ ok: true, … } | { ok: false, message: string }`
(the same as `BoardSettingsAnswer` in `app/src/shared/api.ts`). `message` is a translated sentence
for the user and never carries a file path.

### Dependency Order

1. `shared/i18n` core (types, `resolveUiLanguage`, `createTranslator`, `APP_LANGUAGE_ENABLED = false`) and the `account` area moved into it
2. `settings.ts` field, main-process state owner, the two IPC channels and the change event
3. Preload surface and renderer provider / `useT()`; Account and agent catalog switched to `legacyAreaLanguage`
4. Then, in any order: `app-native-surfaces-translation`, `app-interface-translation` areas, `app-regional-formats` (reads `regionalLocale`)
5. `app-translation-completeness` checks, and the app-level Settings screen (TASK-022, sprint 4); last, S13 flips `APP_LANGUAGE_ENABLED` to `true`

Steps 1–3 ship with the constant `false`, so nothing a user sees changes (S12).

### Open Points
- none

### Amendment Log
- 2026-12-04 | software-architect | § Interfaces: "Preferences screen" replaced by "Settings screen (app-level)": the App language select moves from the project Preferences tab to a new Settings screen opened from `MENU_ITEMS`, reachable with no project open, saving on change through the unchanged `setAppLanguage`; both language controls' help text names the other; § Dependency Order names TASK-022 before S13 | D-020: a machine-wide setting must be reachable without opening a project, and a project tab suggested it was per project
- 2026-12-24 | technical-writer | Settings entry point: `MENU_ITEMS` in `App.tsx` replaced by the `footer` group of `SECTIONS` in `app/src/renderer/navigation/sections.ts` (sidebar foot, beside Runs and Account) | ADR-0124 navigation redesign; no behavior change
